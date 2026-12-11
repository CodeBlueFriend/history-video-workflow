"""Build and query the standalone 长灯说史 case collection with Python 3."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

DIRECTORY = Path(__file__).resolve().parent
CASE_FIELDS = (
    "case_id", "seed_id", "title", "era", "period", "region", "case_type",
    "evidence_grade", "overview", "outcome", "narrative_hook", "length_note",
)
GRADES = ("DOCUMENTED_CASE", "HISTORICAL_TEXT_ACCOUNT", "CASE_COLLECTION_ACCOUNT")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(record, keys):
    values = tuple(record[key] for key in keys)
    require(all(isinstance(value, str) and value.strip() for value in values), f"存在空文本字段 {keys}")
    return values


def add_case(db, case):
    case_id = case["case_id"]
    require(re.fullmatch(r"CASE-[A-Z0-9-]+", case_id), f"案件编号无效 {case_id}")
    fields(case, tuple(key for key in CASE_FIELDS if key != "seed_id"))
    require(case["seed_id"] is None or re.fullmatch(r"F\d+", case["seed_id"]), f"选题库关联编号无效 {case_id}")
    require(len(case["claims"]) >= 3 and len(case["events"]) >= 2 and case["open_questions"],
            f"案件需有至少三条主张、两项事件和待核问题 {case_id}")
    db.execute(
        "INSERT INTO cases VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        tuple(case[key] for key in CASE_FIELDS),
    )
    db.executemany("INSERT INTO case_aliases VALUES (?, ?)", ((case_id, alias) for alias in case["aliases"]))
    for position, person in enumerate(case["people"], 1):
        db.execute("INSERT INTO people VALUES (?, ?, ?, ?, ?)",
                   (case_id, position, *fields(person, ("name", "role", "note"))))
    for position, question in enumerate(case["open_questions"], 1):
        require(isinstance(question, str) and question.strip(), f"空待核问题 {case_id}")
        db.execute("INSERT INTO open_questions VALUES (?, ?, ?)", (case_id, position, question))

    sources = {source["id"]: source for source in case["sources"]}
    require(len(sources) == len(case["sources"]), f"来源编号重复 {case_id}")
    for source in sources.values():
        url = urlsplit(source["url"])
        require(url.scheme == "https" and url.hostname, f"来源 URL 无效 {case_id}/{source['id']}")
        db.execute("INSERT INTO sources VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                   (case_id, *fields(source, ("id", "title", "publisher", "url", "locator", "origin_group", "access"))))

    for claim in case["claims"]:
        db.execute("INSERT INTO claims VALUES (?, ?, ?, ?, ?)",
                   (case_id, *fields(claim, ("id", "text", "certainty", "speech_limit"))))
        supporting_groups = set()
        for ref in claim["refs"]:
            db.execute("INSERT INTO claim_sources VALUES (?, ?, ?, ?, ?)",
                       (case_id, claim["id"], *fields(ref, ("source_id", "locator", "stance"))))
            source = sources[ref["source_id"]]
            if ref["stance"] == "SUPPORTS" and source["access"] != "ABSTRACT_ONLY":
                supporting_groups.add(source["origin_group"])
        if claim["certainty"] == "CORROBORATED":
            require(len(supporting_groups) >= 2, f"互证需要两个独立、实读的来源链 {case_id}/{claim['id']}")
        if claim["certainty"] == "ATTESTED":
            require(supporting_groups, f"记载需要至少一个已读正文支持 {case_id}/{claim['id']}")

    for position, event in enumerate(case["events"], 1):
        require(event["claim_ids"], f"事件未绑定主张 {case_id}/{position}")
        db.execute("INSERT INTO events VALUES (?, ?, ?, ?)",
                   (case_id, position, *fields(event, ("when", "event"))))
        db.executemany("INSERT INTO event_claims VALUES (?, ?, ?)",
                       ((case_id, position, claim_id) for claim_id in event["claim_ids"]))


def build(data_path, db_path):
    content = data_path.read_bytes()
    data = json.loads(content)
    require(data["schema_version"] == 1 and data["cases"], "知识库结构版本不匹配或为空")
    with TemporaryDirectory(dir=db_path.parent) as temporary:
        staging = Path(temporary) / db_path.name
        with closing(sqlite3.connect(staging)) as db:
            db.executescript((DIRECTORY / "schema.sql").read_text(encoding="utf-8"))
            with db:
                db.executemany("INSERT INTO metadata VALUES (?, ?)", [
                    ("schema_version", str(data["schema_version"])),
                    ("release", data["release"]),
                    ("built_on", data["built_on"]),
                    ("corpus_sha256", hashlib.sha256(content).hexdigest()),
                ])
                for case in data["cases"]:
                    add_case(db, case)
                require(not db.execute("PRAGMA foreign_key_check").fetchone(), "案件、证据或事件关联存在缺失")
            require(db.execute("PRAGMA integrity_check").fetchone() == ("ok",), "数据库完整性检查失败")
        staging.replace(db_path)
    return {"cases": len(data["cases"]), "file": str(db_path)}


def records(db, query, args=()):
    return [dict(row) for row in db.execute(query, args)]


def search(db, args):
    conditions, values = [], []
    for field, value in (("era", (args.era or "").strip().removesuffix("代")), ("case_type", args.case_type), ("evidence_grade", args.grade)):
        if value:
            conditions.append(f"instr(c.{field}, ?) > 0")
            values.append(value)
    if args.keyword:
        conditions.append("""(
            instr(c.title || ' ' || c.region || ' ' || c.overview || ' ' || c.outcome, ?) > 0
            OR EXISTS (SELECT 1 FROM case_aliases a WHERE a.case_id = c.case_id AND instr(a.alias, ?) > 0)
            OR EXISTS (SELECT 1 FROM people p WHERE p.case_id = c.case_id AND instr(p.name, ?) > 0)
            OR EXISTS (SELECT 1 FROM claims k WHERE k.case_id = c.case_id AND instr(k.text, ?) > 0)
        )""")
        values.extend([args.keyword] * 4)
    if args.disputed:
        conditions.append("""EXISTS (
            SELECT 1 FROM claims k WHERE k.case_id = c.case_id AND k.certainty IN ('DISPUTED', 'UNVERIFIED')
        )""")
    query = """SELECT c.case_id, c.title, c.era, c.region, c.case_type, c.evidence_grade,
                     c.narrative_hook, c.length_note FROM cases c"""
    if conditions:
        query += " WHERE " + " AND ".join(conditions)
    return records(db, query + " ORDER BY c.case_id", values)


def show(db, case_id):
    matching = records(db, "SELECT * FROM cases WHERE case_id = ?", (case_id,))
    require(matching, f"未找到案件 {case_id}")
    result = matching[0]
    result["aliases"] = [row[0] for row in db.execute(
        "SELECT alias FROM case_aliases WHERE case_id = ? ORDER BY alias", (case_id,))]
    result["people"] = records(db, "SELECT name, role, note FROM people WHERE case_id = ? ORDER BY position", (case_id,))
    result["open_questions"] = [row[0] for row in db.execute(
        "SELECT question FROM open_questions WHERE case_id = ? ORDER BY position", (case_id,))]
    result["sources"] = records(db, """SELECT source_id AS id, title, publisher, url, locator, origin_group, access
                                          FROM sources WHERE case_id = ? ORDER BY source_id""", (case_id,))
    result["claims"] = records(db, """SELECT claim_id AS id, text, certainty, speech_limit
                                         FROM claims WHERE case_id = ? ORDER BY claim_id""", (case_id,))
    for claim in result["claims"]:
        claim["refs"] = records(db, """SELECT source_id, locator, stance FROM claim_sources
                                       WHERE case_id = ? AND claim_id = ? ORDER BY source_id, locator, stance""",
                                (case_id, claim["id"]))
    result["events"] = records(db, """SELECT position, time_label AS "when", event
                                         FROM events WHERE case_id = ? ORDER BY position""", (case_id,))
    for event in result["events"]:
        event["claim_ids"] = [row[0] for row in db.execute(
            "SELECT claim_id FROM event_claims WHERE case_id = ? AND position = ? ORDER BY claim_id",
            (case_id, event.pop("position")))]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DIRECTORY / "案件知识库.sqlite3")
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("search", help="查询案件")
    find.add_argument("keyword", nargs="?")
    find.add_argument("--era")
    find.add_argument("--case-type")
    find.add_argument("--grade", choices=GRADES)
    find.add_argument("--disputed", action="store_true")
    detail = commands.add_parser("show", help="查看案件和证据链")
    detail.add_argument("case_id")
    rebuild = commands.add_parser("build", help="从语料重建数据库")
    rebuild.add_argument("--data", type=Path, default=DIRECTORY / "案件语料.json")
    args = parser.parse_args()
    try:
        if args.command == "build":
            result = build(args.data, args.db)
        else:
            with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                db.row_factory = sqlite3.Row
                result = search(db, args) if args.command == "search" else show(db, args.case_id)
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (ValueError, KeyError, OSError, sqlite3.Error) as exc:
        parser.exit(1, f"案件知识库错误 {exc}\n")


if __name__ == "__main__":
    main()
