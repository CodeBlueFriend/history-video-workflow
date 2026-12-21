"""Locate passages for an editor to reread. These hints never grade or rewrite a story."""
import re
from collections import Counter, defaultdict


_SENTENCE = re.compile(r'[^。！？!?]+[。！？!?]*[”’」』]*')
_META = re.compile(
    r'听众才不?会|读者可以看[到出]|为了?(?:让|使)(?:零背景)?听众'
    r'|(?:这一?段|这里|本段|下段)(?:的作用是|需要交代|负责|要写|用来铺垫)'
    r'|(?:证据映射|段落证据表|逐段审核|配音指令|写稿时注意)'
)
_REFERENCE = re.compile(
    r'《[^《》\n]{1,35}》(?:卷[一二三四五六七八九十百〇零\d]+)?'
    r'|卷[一二三四五六七八九十百〇零\d]+|(?:故宫|研究)专题|原页核[对查]'
    r'|(?:上谕|实录|年谱|记录|编刊本|案卷)(?:中|里)?(?:还|又)?(?:记载|写明|记有|称|说|所录)'
)
_BRIDGE = re.compile(
    r'(?:可是?|但)?(?:问题就?在这里|事情到(?:了)?这一步|说到这里|讲到这里|到[了]?这里'
    r'|换句话说|也就是说|咱们先记住|要弄明白这件事|事情还得从)'
)
_ATTRIBUTION = re.compile(r'([\u3400-\u9fff]{2,4}?)(?:后来|复讯时|在复讯中)?(?:又|还)?(?:说|称)[，：]')


def _citation_cluster(text):
    refs = list(_REFERENCE.finditer(text))
    # Book titles may be items in a story (a gift, a reading list), not citations.
    if len(refs) >= 3 and (any(not ref[0].endswith('》') for ref in refs)
                           or re.search(r'记载|提到|写道|》说|据《|所载|记为|所说', text)):
        return refs[0].start(), refs[2].end()


def _echoes(sentences, flag):
    """Compare adjacent and distant passages by shared Chinese character pairs."""
    previous = []
    postings = defaultdict(list)
    reported = set()
    for sentence in sentences:
        for part in re.finditer(r'[^；;]+', sentence['quote']):
            phrase = part.group()
            # An intentional reprise of a line of verse need not repeat its explanation.
            key = re.sub(r'\W', '', re.sub('“[^”]*”', '', phrase))
            if len(key) < 12 or '欢迎来到长灯说史' in key or '这里是长灯说史' in key:
                continue
            location = dict(paragraph_id=sentence['paragraph_id'],
                            quote=phrase, start=sentence['start'] + part.start())
            pairs = set(zip(key, key[1:]))
            overlap = Counter(i for pair in pairs for i in postings[pair])
            # Prefer the closest wording, then the earliest occurrence on a tie.
            if overlap:
                def similarity(i):
                    return 2 * overlap[i] / (len(pairs) + previous[i][1]), -i

                i = max(overlap, key=similarity)
                earlier = previous[i][0]
                ids = (earlier['paragraph_id'], location['paragraph_id'])
                if overlap[i] >= 9 and similarity(i)[0] >= .56 and ids not in reported:
                    reported.add(ids)
                    flag('TEXT_ECHO', location,
                         '两处措辞相近，可能重复解释了同一件事。',
                         '对照前后两处，保留改口、复查、新后果和必要回扣。若没有新信息，合并重复的解释。',
                         earlier)
            for pair in pairs:
                postings[pair].append(len(previous))
            previous.append((location, len(pairs)))


def analyze(paragraphs):
    """Return JSON-ready editorial hints. Offsets index the unmodified paragraph in code points."""
    paragraphs = list(paragraphs)
    findings = []
    sentences = []

    def flag(code, location, reason, suggestion, related=None):
        finding = dict(location, code=code, reason=reason, suggestion=suggestion)
        if related:
            finding['related'] = related
        findings.append(finding)

    bridges = {}
    questions, fragments, attributions = [], [], []
    last_speaker = None
    for index, paragraph in enumerate(paragraphs):
        pid, text = paragraph['id'], paragraph['text']
        citations = _citation_cluster(text)
        if citations:
            start, end = citations
            flag('SOURCE_DENSITY', dict(paragraph_id=pid, start=start, quote=text[start:end]),
                 '一段里接连出现书名、卷次或引文出处，人物的行动容易被打断。',
                 '把检索细节留在资料里。正文交代谁在何种情况下说了什么，保留传闻、刑供和未查实等限定。')

        speaker = _ATTRIBUTION.match(text)
        name = speaker[1] if speaker else None
        if name != last_speaker:
            attributions.clear()
        last_speaker = name
        if speaker:
            attributions.append(dict(paragraph_id=pid, quote=speaker[0], start=0))
            if len(attributions) == 3:
                flag('ATTRIBUTION_RUN', attributions[-1],
                     '连续三段以同一人的转述开头，听众可能难以分清每次新增的内容。',
                     '保留说话人和供述性质，试按遭遇、行动和后果衔接。同一人先后改口时，明确指出变化。',
                     attributions[0])

        for match in _SENTENCE.finditer(text):
            quote = match.group().strip()
            words = re.sub(r'\W', '', quote)
            if not words:
                continue
            pos = dict(paragraph_id=pid, quote=quote, start=match.start() + match.group().index(quote))
            sentences.append(pos)
            if _META.search(quote):
                flag('META_NARRATION', pos, '句子可能在讲写法或预判听众反应。',
                     '直接讲人物遭遇和证据的分歧，把编辑意图放在审核说明里。')
            bridge = _BRIDGE.match(quote)
            if bridge:
                last_index, last = bridges.get(bridge[0], (-10, None))
                if index - last_index <= 3:
                    flag('REPEATED_BRIDGE', pos, '相邻几段使用了同一句过桥话。',
                         '比较两处各引出什么变化，缺少新信息的一处可直接从人物行动讲起。', last)
                bridges[bridge[0]] = index, pos

            if quote.endswith(('？', '?')) and not re.search('[“「『]', quote):
                questions.append(pos)
                if len(questions) == 3:
                    flag('QUESTION_RUN', pos, '连续三句以提问收尾，疑点可能堆在了一起。',
                         '抓住最让人不解的一件事，先用具体遭遇推进，再看是否需要追问。', questions[0])
            else:
                questions.clear()
            if len(words) <= 4 and quote.endswith('。'):
                fragments.append(pos)
                if len(fragments) == 4:
                    flag('FRAGMENT_RUN', pos, '连续四个极短的陈述句，可能打断动作或因果关系。',
                         '连读前后句，把一次动作或一个因果关系讲完整，保留有意的强调。', fragments[0])
            else:
                fragments.clear()
            longest = max(len(re.sub(r'\W', '', chunk)) for chunk in re.split('[，、：；,:;]', quote))
            if longest >= 40 or len(words) >= 75:
                flag('LONG_CLAUSE', pos, '一句中需要连续记住的内容较多。',
                     '试读时留意主语和时间。可在行动转向或结果出现时换句，保持官称、姓名和因果完整。')

    _echoes(sentences, flag)
    order = {p['id']: i for i, p in enumerate(paragraphs)}
    findings.sort(key=lambda f: (order[f['paragraph_id']], f['start'], f['code']))
    return {'summary': {'paragraph_count': len(paragraphs), 'finding_count': len(findings),
                        'by_code': dict(Counter(f['code'] for f in findings))},
            'findings': findings}
