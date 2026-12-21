from copy import deepcopy

from history_workflow.core import SCORES
from history_workflow.story_audit import inspect_state


def test_chapter_repetition_is_grouped_and_does_not_change_the_snapshot():
    state = {'chapter_budget': {'chapters': [
        {'id': '一', 'transition': '回到当夜。', 'new_information': '发现空船'},
        {'id': '二', 'transition': ' 回到当夜 ', 'new_information': '找到船主'},
        {'id': '三', 'transition': '追问船钱。', 'new_information': '发现空船'},
    ]}}
    original = deepcopy(state)
    assert {(f['code'], f['location']) for f in inspect_state(state)} == {
        ('REPEATED_TRANSITION', '一、二'), ('REPEATED_NEW_INFORMATION', '一、三')}
    assert state == original


def test_links_are_checked_per_claim_and_in_both_directions():
    state = {
        'script': {'paragraphs': [{'id': 'P001', 'text': '船不见了。'},
                                  {'id': 'P002', 'text': '船主报了官。'}]},
        'claims': {'C1': {'sources': ['A', 'B'], 'paragraphs': ['P001']},
                   'C2': {'sources': ['C'], 'paragraphs': ['P002']}},
        'paragraph_evidence': {'paragraphs': [
            {'id': 'P001', 'nature': 'FACT', 'claims': ['C1', 'C2'], 'sources': ['B']}]},
    }
    results = inspect_state(state)
    assert [(r['code'], r['location']) for r in results] == [
        ('SOURCE_CLAIM_MISMATCH', 'P001'), ('REVERSE_MAP_MISMATCH', 'P001'),
        ('REVERSE_MAP_MISMATCH', 'P002'), ('UNCOVERED_PARAGRAPH', 'P002')]
    assert all('C2' in row['detail'] for row in results[:3])


def test_only_separate_greeting_and_configured_last_paragraph_are_exempt():
    state = {
        'narration_profile': {'greeting': '大家好。'},
        'writing_rules': {'closing': {'text': '谢谢。'}},
        'script': {'paragraphs': [{'id': 'P1', 'text': '船去哪了？'},
                                  {'id': 'P2', 'text': '大家好。'},
                                  {'id': 'P3', 'text': '大家好。船主从未报官。'},
                                  {'id': 'P4', 'text': '谢谢。'}]},
        'paragraph_evidence': {'paragraphs': [
            {'id': pid, 'nature': 'GREETING_CLOSING'} for pid in ('P1', 'P2', 'P3', 'P4')]},
    }
    assert [(r['code'], r['location']) for r in inspect_state(state)] == [
        ('MISUSED_GREETING_CLOSING', 'P1'), ('MISUSED_GREETING_CLOSING', 'P3')]


def test_legacy_uses_claim_index_and_does_not_invent_a_missing_v8_map():
    assert inspect_state({}) == []
    state = {'script': {'paragraphs': [{'id': 'P1', 'text': '一条船'}]},
             'claims': {'C1': {'paragraphs': ['P1']}}}
    assert inspect_state(state) == []
    state['narration_profile'] = {'version': 2}
    assert [r['code'] for r in inspect_state(state)] == ['UNCOVERED_PARAGRAPH']


def test_review_comparison_requires_all_six_scores_and_identical_reasons():
    scores = {key: {'score': value, 'reason': '已逐段检查'} for key, value in SCORES.items()}
    state = {'reviews': {
        'oral': {'scores': scores},
        'narrative': {'scores': dict(reversed(list(scores.items())))},
        'fact': {'scores': {**scores, 'accuracy': {'score': 30, 'reason': '核查了船主的口供'}}},
        'coherence': {'scores': {}}, 'clean': {'scores': {}}, 'outline': {'scores': scores},
    }}
    original = deepcopy(state)
    assert [(r['code'], r['location']) for r in inspect_state(state)] == [
        ('IDENTICAL_REVIEW_SCORES', 'narrative、oral')]
    assert state == original
