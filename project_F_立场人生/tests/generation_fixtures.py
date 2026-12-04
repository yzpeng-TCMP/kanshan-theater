"""离线测试共享夹具与 FakeModelClient（不依赖外网和真实密钥）。"""

from __future__ import annotations

import json
from copy import deepcopy
from typing import Any, Dict, List, Optional, Sequence, Union

from generation.contracts import ModelResponse, ProviderCallError, TokenUsage


def make_valid_input(
    *,
    request_id: str = "req-valid-01",
    material_version: str = "mat-v1",
    vote_stance_id: str = "side_a",
    reason: Optional[str] = "我想理解对方在这个节点为什么不肯让步。",
) -> Dict[str, Any]:
    return {
        "request_id": request_id,
        "material_version": material_version,
        "question": {
            "url": "https://www.zhihu.com/question/999000111",
            "title": "测试议题：项目上线前发现核心模块存在边界风险，应先发布还是先延期补测？",
            "ballot_prompt": "在交付期限临近但仍有未验证风险时，你倾向按期先发，还是先延期补测？",
            "stances": [
                {"id": "side_a", "label": "按期先发"},
                {"id": "side_b", "label": "先延期补测"},
            ],
        },
        "vote": {
            "stance_id": vote_stance_id,
            "reason": reason,
        },
        "evidence": [
            {
                "id": "e1",
                "url": "https://www.zhihu.com/question/999000111/answer/1001",
                "attribution": "测试答主甲",
                "account_id": "acct-1",
                "kind": "checked_paraphrase",
                "text": "答主甲自述曾因赶上线跳过压测，次日高峰期触发连锁故障，返工花了双倍人力。",
                "time_note": "上线决定前只知道压测未覆盖峰值；故障在上线次日才暴露。",
                "limits": "仅说明技术返工代价，未提及合作方违约条款。",
            },
            {
                "id": "e2",
                "url": "https://www.zhihu.com/question/999000111/answer/1002",
                "attribution": "测试答主乙",
                "account_id": "acct-2",
                "kind": "original_excerpt",
                "text": "如果提前两天把最小回滚预案和灰度开关补齐，即便延迟一天发布也能保住线上稳定。",
                "time_note": "在评估延期成本时提出的替代方案。",
                "limits": "未交代客户是否接受一天缓冲期。",
            },
            {
                "id": "e3",
                "url": "https://www.zhihu.com/question/999000111/answer/1003",
                "attribution": "测试答主丙",
                "account_id": "acct-3",
                "kind": "search_summary",
                "text": "摘要提到不少团队会在发布前犹豫是否延期。",
            },
        ],
    }


def make_valid_ready_candidate() -> Dict[str, Any]:
    return {
        "status": "ready",
        "game": {
            "role": {
                "label": "负责本次发布拍板的技术负责人",
                "target_stance_id": "side_b",
                "perspective": "担心未做峰值压测直接上线会引发次日连锁故障，导致更大范围返工。",
                "is_composite": True,
                "composite_note": "结合答主甲的故障经历与答主乙的缓冲预案编排。",
                "claim_ids": ["c1", "c2"],
            },
            "claims": [
                {
                    "id": "c1",
                    "text": "答主甲因赶上线跳过压测，次日高峰期出现连锁故障并导致双倍返工。",
                    "kind": "reported",
                    "evidence_ids": ["e1"],
                    "basis": None,
                },
                {
                    "id": "c2",
                    "text": "先补最小回滚预案和灰度开关可将线上风险控制在可恢复范围。",
                    "kind": "reported",
                    "evidence_ids": ["e2"],
                    "basis": None,
                },
                {
                    "id": "c3",
                    "text": "若当天先补压测和灰度开关，可降低峰值崩溃概率，但需承担延期沟通成本。",
                    "kind": "inferred",
                    "evidence_ids": ["e1", "e2"],
                    "basis": "结合答主甲未压测故障后果与答主乙灰度缓冲方案推演。",
                },
                {
                    "id": "c4",
                    "text": "若跳过压测直接全量发布，次日高峰来临时缺乏快速降级手段。",
                    "kind": "inferred",
                    "evidence_ids": ["e1"],
                    "basis": "依据答主甲同类场景的次日高峰故障经历推演。",
                },
                {
                    "id": "c5",
                    "text": "距原定窗口还剩 24 小时，团队可选择今晚投入人力方向。",
                    "kind": "setting",
                    "evidence_ids": [],
                    "basis": None,
                },
            ],
            "act1": {
                "id": "act1",
                "situation": "距离发布窗口还有 24 小时，核心路径只做过低流量冒烟，峰值压测尚未执行。",
                "claim_ids": ["c1", "c5"],
                "options": [
                    {
                        "id": "a1_delay",
                        "label": "推迟一天上线，今晚先补灰度开关与最小压测",
                        "change": {
                            "id": "chg_delay",
                            "description": "团队拥有了灰度开关和基础压测基线，但耗掉了原本预留的次日联调余量。",
                            "claim_ids": ["c2", "c3"],
                        },
                        "act2": {
                            "id": "act2_after_delay",
                            "situation": "次日准备按灰度发布，业务方追问为何比原约定晚了一天。",
                            "claim_ids": ["c2", "c3"],
                            "uses_change_id": "chg_delay",
                            "constraint": "已有灰度开关可先放 10% 流量验证，但必须立即向业务方解释延期原因并承诺观察节点。",
                            "options": [
                                {
                                    "id": "a2_d_canary",
                                    "label": "按 10% 灰度放量并给出整点观测表",
                                    "ending": {
                                        "id": "end_1",
                                        "result": "借助灰度开关分段验证峰值表现，风险可随时回切。",
                                        "claim_ids": ["c2", "c3"],
                                        "still_unknown": ["客户是否会因此调整后续排期"],
                                    },
                                },
                                {
                                    "id": "a2_d_full",
                                    "label": "为赶进度直接切全量以缩短延期时长",
                                    "ending": {
                                        "id": "end_2",
                                        "result": "缩短了对齐时间，但若压测未覆盖的边界暴露仍需触发预留回滚。",
                                        "claim_ids": ["c3"],
                                        "still_unknown": ["全量瞬间峰值是否触发新瓶颈"],
                                    },
                                },
                            ],
                        },
                    },
                    {
                        "id": "a1_ship",
                        "label": "按原约定准时全量发布，把压测留到上线后补",
                        "change": {
                            "id": "chg_ship",
                            "description": "守住了当天发布时间表，但线上运行着未做灰度隔离的全量版本。",
                            "claim_ids": ["c1", "c4"],
                        },
                        "act2": {
                            "id": "act2_after_ship",
                            "situation": "次日早高峰监控告警升高，尚未建立灰度隔离与一键回滚。",
                            "claim_ids": ["c1", "c4"],
                            "uses_change_id": "chg_ship",
                            "constraint": "没有灰度开关只能整站停服回退或边扛流量边热修，人力会被迫翻倍救火。",
                            "options": [
                                {
                                    "id": "a2_s_rollback",
                                    "label": "立即整站回退到上一版本",
                                    "ending": {
                                        "id": "end_3",
                                        "result": "保住了核心数据一致，但前一天已对外公布的新功能暂时下线。",
                                        "claim_ids": ["c1", "c4"],
                                        "still_unknown": ["外部合作方的追责方式"],
                                    },
                                },
                                {
                                    "id": "a2_s_hotfix",
                                    "label": "维持线上运行并投入双倍人力热修",
                                    "ending": {
                                        "id": "end_4",
                                        "result": "团队被迫高负荷排查并返工，修复成本明显高于事前压测。",
                                        "claim_ids": ["c1", "c4"],
                                        "still_unknown": ["故障持续时长对次周迭代的影响"],
                                    },
                                },
                            ],
                        },
                    },
                ],
            },
        },
    }


def make_valid_ready_review() -> Dict[str, Any]:
    return {
        "verdict": "pass",
        "perspective_support": {
            "claim_ids": ["c1", "c2"],
            "evidence_ids": ["e1", "e2"],
            "reason": "答主甲说明了跳过压测后的返工风险，答主乙提供了灰度缓冲依据。",
        },
        "branch_effects": [
            {
                "act1_option_id": "a1_delay",
                "act2_id": "act2_after_delay",
                "uses_change_id": "chg_delay",
                "claim_ids": ["c2", "c3"],
                "evidence_ids": ["e2"],
                "substantive_difference": "第一步补齐灰度开关后，第二幕可以按 10% 放量控制风险，代价是需向业务方说明延期。",
                "is_substantive": True,
            },
            {
                "act1_option_id": "a1_ship",
                "act2_id": "act2_after_ship",
                "uses_change_id": "chg_ship",
                "claim_ids": ["c1", "c4"],
                "evidence_ids": ["e1"],
                "substantive_difference": "第一步未留灰度与压测后，第二幕高峰告警只能整站回退或双倍人力热修。",
                "is_substantive": True,
            },
        ],
        "issues": [],
    }


class FakeModelClient:
    """按预设序列返回响应或抛出 ProviderCallError 的离线模型替身。"""

    def __init__(
        self,
        steps: Sequence[Union[Dict[str, Any], ProviderCallError, ModelResponse]],
        *,
        model_name: str = "deepseek-chat-fake",
    ) -> None:
        self._steps = list(steps)
        self._model_name = model_name
        self.calls: List[Dict[str, Any]] = []

    @property
    def model_name(self) -> str:
        return self._model_name

    def complete_json(
        self,
        *,
        system_prompt: str,
        user_prompt: str,
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> ModelResponse:
        self.calls.append(
            {
                "system_prompt": system_prompt,
                "user_prompt": user_prompt,
                "temperature": temperature,
                "max_tokens": max_tokens,
            }
        )
        if not self._steps:
            raise AssertionError("FakeModelClient ran out of scripted responses")
        nxt = self._steps.pop(0)
        if isinstance(nxt, ProviderCallError):
            raise nxt
        if isinstance(nxt, ModelResponse):
            return nxt
        return ModelResponse(
            data=deepcopy(nxt),
            elapsed_ms=25,
            usage=TokenUsage(prompt_tokens=100, completion_tokens=200, total_tokens=300),
            model=self._model_name,
            finish_reason="stop",
        )


def make_assembled_ready_response(
    *,
    input_pkg: Optional[Dict[str, Any]] = None,
    candidate: Optional[Dict[str, Any]] = None,
    game_id: str = "game_test_001",
) -> Dict[str, Any]:
    pkg = input_pkg or make_valid_input()
    cand = candidate or make_valid_ready_candidate()
    ev_by_id = {item["id"]: item for item in pkg["evidence"]}
    sources = []
    seen = set()
    for claim in cand["game"]["claims"]:
        for eid in claim["evidence_ids"]:
            if eid in ev_by_id and eid not in seen:
                seen.add(eid)
                sources.append(deepcopy(ev_by_id[eid]))
    return {
        "schema_version": 1,
        "request_id": pkg["request_id"],
        "material_version": pkg["material_version"],
        "status": "ready",
        "game_id": game_id,
        "game": deepcopy(cand["game"]),
        "sources": sources,
    }


def make_gap_example_01_response() -> Dict[str, Any]:
    return json.loads(
        """
        {
          "status": "insufficient_material",
          "schema_version": 1,
          "request_id": "gap-example-01",
          "material_version": "single-excerpt-v1",
          "supported": [
            {
              "text": "收入中断后，她用这笔钱负担了一部分开支。",
              "evidence_ids": ["e1"]
            }
          ],
          "gaps": [
            {
              "type": "perspective",
              "detail": "还缺当事人谈到婚前是谁提出金额、为什么当时希望给足的材料。",
              "impact": "现有自述写的是婚后怎样用钱，无法据此安排以婚前坚持该金额为出发点的第一幕。"
            }
          ],
          "source_ids": ["e1"]
        }
        """
    )
