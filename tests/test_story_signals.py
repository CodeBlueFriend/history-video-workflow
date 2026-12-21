import json

from history_workflow.story_signals import analyze


def findings(*texts):
    rows = [{'id': f'P{i:03}', 'text': text} for i, text in enumerate(texts, 1)]
    original = {p['id']: p['text'] for p in rows}
    report = analyze(rows)
    assert json.loads(json.dumps(report)) == report
    assert original == {p['id']: p['text'] for p in rows}
    for item in report['findings']:
        for spot in (item, item.get('related')):
            if spot:
                start, quote = spot['start'], spot['quote']
                assert quote and original[spot['paragraph_id']][start:start + len(quote)] == quote
    return report['findings']


def test_distinguishes_author_instructions_from_actual_audience_and_evidence():
    assert not findings(
        '各位朋友，大家好，欢迎来到长灯说史。',
        '讲席上坐着听众，有人听后赞叹，有人施舍财物。',
        '看过电视剧《雍正王朝》的朋友，或许对曾静案有印象。',
        '张熙受了刑。这是审讯中的供词，尚未查实。九卿只是拟判，皇帝还没下令。',
        '箱里装着《史记》《汉书》和《后汉书》。',
        '为什么是他？他犯了什么错？先从一封信说起。',
    )
    results = findings(
        '到了九卿奏本，文书才从讯问转为官员请刑。 顺着这个变化讲，听众才不会把供词本身误当成判决。',
        '读者可以看到他在公开文本里把宽免和查明流言来源连在一起。',
    )
    assert [r['code'] for r in results] == ['META_NARRATION', 'META_NARRATION']
    assert results[0]['quote'].startswith('顺着')


def test_distant_paraphrase_and_adjacent_restatement_have_two_locations():
    results = findings(
        '他帮助过有名望的士人，也帮助过许多普通人。',
        '不同的事。', '又过了一年。', '到了秋天。', '他回来了。',
        '朱家平日帮人，并不爱夸耀自己的功劳。他救助过有名望的士人，也救助过贫困无依的普通人；季布落难时，就得到了他的庇护。',
        '年谱所录的会讯说法还提到，张汶祥在新市镇做过小当铺生意，地方上不许他继续经营；他因此又把这件事记作对马新贻的不满。',
        '年谱所录会讯还提到，张汶祥在新市镇开过小当铺，地方不许他继续经营；报告又称，他早先几次寻找行刺机会都没有得手。',
    )
    assert [(r['related']['paragraph_id'], r['paragraph_id']) for r in results
            if r['code'] == 'TEXT_ECHO'] == [('P001', 'P006'), ('P007', 'P008')]


def test_cross_paragraph_runs_are_reported_once_and_reset_on_new_material():
    results = findings('他是谁？钱从哪里来？', '他为何不说？谁能作证？',
                       '话说完了。他走了。', '天黑了。门关了。人散了。',
                       '方小庚后来还说，有人来买瓜子。', '方小庚说，自己被带走了。', '方小庚还说，自己并不知情。',
                       '张克友还说，当时没有对质。')
    assert [r['code'] for r in results] == ['QUESTION_RUN', 'FRAGMENT_RUN', 'ATTRIBUTION_RUN']
    assert results[0]['related']['paragraph_id'] == 'P001'
    assert results[-1]['related']['paragraph_id'] == 'P005'


def test_specific_editing_hints_for_citations_long_units_and_stock_bridges():
    results = findings(
        '事情到了这一步，他才动身。',
        '《史记》记载此事。《汉书》所载又有不同。年谱所录更加简短。',
        '事情到了这一步，门外又来了一个人。',
        '这时前来传达皇帝命令的人却在半路碰上了刚刚从城里出来准备到边关去接替那位老将军的新任主帅。',
    )
    assert [r['code'] for r in results] == ['SOURCE_DENSITY', 'REPEATED_BRIDGE', 'LONG_CLAUSE']
    assert '保留' in results[0]['suggestion']
    assert results[1]['related']['paragraph_id'] == 'P001'
