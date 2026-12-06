"""符合 generation/schema_v1.json 的高额彩礼脱敏测试预览样例（未实时调用模型）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List, Mapping, Optional

from generation.contracts import (
    SCHEMA_VERSION,
    build_sources_index,
    make_error_response,
    make_insufficient_response,
    make_ready_response,
)
from generation.presets import (
    GAP_EXAMPLE_01_INPUT,
    HIGH_BRIDE_PRICE_EVIDENCE,
    HIGH_BRIDE_PRICE_QUESTION,
)

HIGH_BRIDE_PRICE_BALLOT_QUESTION: Dict[str, Any] = {
    **deepcopy(HIGH_BRIDE_PRICE_QUESTION),
    "background": (
        "这道知乎问题围绕婚前筹备彩礼展开：一方担心大额款项挤占原本另有用途的资金并带来婚前借款压力，"
        "另一方担心婚后工作中断或资金保管权未落实时缺乏生活保障。首票只按你现在的直觉选择。"
    ),
}

_EVIDENCE_BY_ID: Dict[str, Dict[str, Any]] = {
    item["id"]: item for item in HIGH_BRIDE_PRICE_EVIDENCE
}


def _build_pay_first_game() -> Dict[str, Any]:
    """玩家投「婚前先给足」时，进入「先重新谈金额和安排」一方的女方综合视角。"""
    return {
        "role": {
            "label": "正在谈婚论嫁、同时盘算婚后保障的女方",
            "target_stance_id": "renegotiate",
            "perspective": "你担心婚前没谈清钱的去向和保管方式，婚后一旦停工或急用钱，手头就没有自己能动用的钱。",
            "is_composite": True,
            "composite_note": (
                "本角色综合三位女方当事人的公开自述编排：不同家庭的彩礼数额、"
                "已有存款与辞职经过各自独立，复盘可按出处逐条回查。"
            ),
            "claim_ids": ["c_f1", "c_f2", "c_f3"],
        },
        "claims": [
            {
                "id": "c_f1",
                "text": "女方家曾提出 58.8 万元彩礼并说明会还给男方父母、女方另给小家庭 8.8 万元。",
                "kind": "reported",
                "evidence_ids": ["e2"],
                "basis": None,
            },
            {
                "id": "c_f7",
                "text": "第二次沟通时，男方家仍称借不到这么多钱，且长辈要求她「懂事」，使她对婚期开始犹豫。",
                "kind": "reported",
                "evidence_ids": ["e2"],
                "basis": None,
            },
            {
                "id": "c_f2",
                "text": "一位女方婚前大部分工资交男友管理，双方虽谈好调整接近一万元的已有存款保管方式却一直未落实，再谈改条件时她手上只剩几百元。",
                "kind": "reported",
                "evidence_ids": ["e3"],
                "basis": None,
            },
            {
                "id": "c_f3",
                "text": "一位女方婚后因怀孕辞职，用结婚所收 10 万元彩礼补家用与付产检并转给丈夫 5 万元备生产，孕 37 周时仍担心生育后就业与现金分担。",
                "kind": "reported",
                "evidence_ids": ["e4"],
                "basis": None,
            },
            {
                "id": "c_f4",
                "text": "若在筹款和保管方式尚未谈实的情况下硬把婚期往前推，婚前未落地的账户约定并不会自动生效，遇到停工用钱时更缺乏缓冲余地。",
                "kind": "inferred",
                "evidence_ids": ["e3", "e4"],
                "basis": "结合婚前已有存款保管未落实的经历，以及孕期收入中断后依赖储备金付产检与家用的自述推演。",
            },
            {
                "id": "c_f5",
                "text": "在婚前当面把退还安排与保管方式摆到台面，能早点看清双方能否承担，但若对方确实借不到全额，原定婚期与长辈关系会立刻承压。",
                "kind": "inferred",
                "evidence_ids": ["e2", "e3"],
                "basis": "依据两次说明退还仍借不到且被劝「懂事」引发婚期犹豫的自述，以及再谈保管条件遭遇改口的经历推演。",
            },
            {
                "id": "c_f6",
                "text": "距离长辈催定婚期的时间节点越来越近，眼下要先决定谈钱还是先定婚期。",
                "kind": "setting",
                "evidence_ids": [],
                "basis": None,
            },
        ],
        "act1": {
            "id": "act1_female",
            "situation": [
                "双方家里准备敲定婚期，长辈在等你答复。你家已经提出彩礼金额，也说明了退还安排。",
                "你曾和伴侣口头说好调整近一万元已有存款的保管方式，迟迟没落实。你手头平时只剩几百元。",
                "你担心婚前谈不清钱的去向和保管方式，婚后万一停工或急用钱，就没有一笔自己能动用的资金。",
            ],
            "claim_ids": ["c_f1", "c_f2", "c_f6"],
            "options": [
                {
                    "id": "opt1_clarify",
                    "label": "趁定婚期前把退还安排与资金保管权重新坐下来谈实，不明确就不推进下一步",
                    "change": {
                        "id": "chg_clarify",
                        "description": (
                            "你坚持婚前先把谁能动用钱和退还条件谈清，看清了对方当下真实的筹款上限与长辈态度，"
                            "但也因此打乱了原定的结婚时间表。"
                        ),
                        "claim_ids": ["c_f1", "c_f7", "c_f5"],
                    },
                    "act2": {
                        "id": "act2_clarify",
                        "situation": (
                            "第二次见面你再次说明彩礼会退还男方父母、你家还会另给小家庭补贴，对方仍明确表示借不到这么多，"
                            "男方长辈甚至觉得你「不够懂事」。原本计划在 28 岁按期结婚的想法已经动摇。"
                        ),
                        "claim_ids": ["c_f1", "c_f7", "c_f5"],
                        "uses_change_id": "chg_clarify",
                        "constraint": (
                            "婚期推进已经停下来，退还承诺并没有消除男方眼下的借款上限；现在你无法再「先结了再说」，"
                            "只能在守住婚前明确边界或重估双方条件之间做取舍。"
                        ),
                        "options": [
                            {
                                "id": "opt2_clarify_hold",
                                "label": "暂缓结婚安排，坚持先把资金保管与双方可承担方案落到实处",
                                "ending": {
                                    "id": "end_f_hold",
                                    "result": (
                                        "你保住了不在模糊状态下仓促签约或借债成婚的底线，避免了日后在未落实保管方式时陷入被动；"
                                        "代价是婚期被迫推迟甚至面临关系重新评估。"
                                    ),
                                    "claim_ids": ["c_f1", "c_f2", "c_f7", "c_f5"],
                                    "still_unknown": [
                                        "男方最终能否凑足或愿意接受何种分期与保管方式",
                                        "你的父母愿不愿意调低原先提出的数字",
                                    ],
                                },
                            },
                            {
                                "id": "opt2_clarify_rework",
                                "label": "在保留一笔个人可控应急备用金的前提下，提出下调总额或改写婚前书面约定",
                                "ending": {
                                    "id": "end_f_rework",
                                    "result": (
                                        "把争议焦点从单纯的彩礼总额拉回到婚后谁能支取应急款，缓解了对方当下借不到大额现金的死结，"
                                        "但仍需与双方父母反复沟通改口。"
                                    ),
                                    "claim_ids": ["c_f2", "c_f3", "c_f5"],
                                    "still_unknown": [
                                        "双方父母是否同意修改原本提出的金额安排",
                                        "改写约定后婚前能否实际完成账户划转",
                                    ],
                                },
                            },
                        ],
                    },
                },
                {
                    "id": "opt1_defer",
                    "label": "先顾全长辈面子按原节奏定下婚事，把钱的保管方式和个人预留留到婚后再慢慢调",
                    "change": {
                        "id": "chg_defer",
                        "description": (
                            "婚期如期推进，没有在饭桌上和男方家正面僵持，但已有存款（接近一万元）的保管方式与婚后应急金"
                            "一直没有在实质账户上落实，你日常可独立动用的现金仍然很少。"
                        ),
                        "claim_ids": ["c_f2", "c_f4"],
                    },
                    "act2": {
                        "id": "act2_defer",
                        "situation": (
                            "婚后进入怀孕辞职或收入暂时中断的阶段，产检、家用与待产开支接踵而至。此前说好的账户调整一直没办妥，"
                            "对方还希望改用原条件或把钱挪作他用，你手上只剩下几百元零散现金。"
                        ),
                        "claim_ids": ["c_f2", "c_f3", "c_f4"],
                        "uses_change_id": "chg_defer",
                        "constraint": (
                            "因为婚前没有把独立可控的资金落到账户上，此刻停工需要用钱时缺少现成缓冲；"
                            "现在再重提单独保管不仅耗费精力，还可能直接牵动家庭分工与关系去留。"
                        ),
                        "options": [
                            {
                                "id": "opt2_defer_retalk",
                                "label": "在产检与生活支出迫近时，强硬要求立即拿回部分资金独立保管权",
                                "ending": {
                                    "id": "end_f_retalk",
                                    "result": (
                                        "迫使家庭正视收入中断期必须有人承担产检与日常现金流的问题，但因为婚前未立规矩，"
                                        "此时再谈往往伴随激烈摩擦与是否继续共同生活的压力。"
                                    ),
                                    "claim_ids": ["c_f2", "c_f3", "c_f4"],
                                    "still_unknown": [
                                        "伴侣最终是否会交出资金支配权",
                                        "你能否在生育后顺利重返职场、恢复独立收入",
                                    ],
                                },
                            },
                            {
                                "id": "opt2_defer_stretch",
                                "label": "暂不翻旧账，先靠自己手上零散余额和婚内转款勉强应付眼前产检与家用",
                                "ending": {
                                    "id": "end_f_stretch",
                                    "result": (
                                        "短期内维持了表面和气，但手头现金持续吃紧，一旦产生额外医疗或育儿开支，"
                                        "个人独立周转的空间已所剩无几。"
                                    ),
                                    "claim_ids": ["c_f3", "c_f4"],
                                    "still_unknown": [
                                        "产后现金耗尽时伴侣与双方家庭的实际分担比例",
                                        "育儿期间你需要多久才能重返职场",
                                    ],
                                },
                            },
                        ],
                    },
                },
            ],
        },
    }


def _build_renegotiate_game() -> Dict[str, Any]:
    """玩家投「先重新谈金额和安排」时，进入「婚前先给足」一方的男方综合视角。"""
    return {
        "role": {
            "label": "婚前正凑钱应对彩礼与装修开支的男方",
            "target_stance_id": "pay_first",
            "perspective": "你怕婚前没凑齐说好的金额，婚事就会卡住。父母能出的有限，挪用装修款或借钱也会挤压你婚后能用的现钱。",
            "is_composite": True,
            "composite_note": (
                "本角色综合两位男方当事人的公开自述编排：两家人各自的彩礼金额、"
                "回礼经过与外债细节各自独立，复盘可按出处逐条回查。"
            ),
            "claim_ids": ["c_m1", "c_m2"],
        },
        "claims": [
            {
                "id": "c_m1",
                "text": "一位男方父母愿出 10 万元，他需从婚房装修款中挪出 8.8 万元凑齐 18.8 万元并告知伴侣；当时只知道会回礼，但不知道具体数额。",
                "kind": "reported",
                "evidence_ids": ["e1"],
                "basis": None,
            },
            {
                "id": "c_m6",
                "text": "订婚当天，女方母亲留下 2.8 万元并将 16 万元退给男方父母，父母把回款交给他，装修得以如期进行。",
                "kind": "reported",
                "evidence_ids": ["e1"],
                "basis": None,
            },
            {
                "id": "c_m2",
                "text": "另一位男方婚前同时有 12 万元彩礼及房、车、装修开销并借了 3 万多元；婚后孩子治疗需两万多元时，岳母所留称有 15 万元的银行卡未能即时取用，最终岳母出 5000 元、父亲借钱及自己筹措，工资还要还贷。",
                "kind": "reported",
                "evidence_ids": ["e5"],
                "basis": None,
            },
            {
                "id": "c_m3",
                "text": "若在不知回礼数额时从婚房装修款挪钱凑齐彩礼，订婚前装修进度会直接系于之后能否如期拿到可支配的回款。",
                "kind": "inferred",
                "evidence_ids": ["e1"],
                "basis": "根据男方在不知回礼数额情况下从婚房装修款挪出 8.8 万元凑齐彩礼的处境推演。",
            },
            {
                "id": "c_m4",
                "text": "若婚前不动装修款而改靠外部借款凑齐开支，婚后现金流会被债务和车贷持续占用，遇到孩子突发治疗费用且名义备用卡无法即时取用时只能再次借钱。",
                "kind": "inferred",
                "evidence_ids": ["e5"],
                "basis": "根据婚前借债 3 万多后月工资同时还贷、孩子治疗费两万多时银行卡未能即时取用而被迫由父亲借钱应急的自述推演。",
            },
            {
                "id": "c_m5",
                "text": "订婚日子临近，父母已给出最高出资额度，还差一笔钱必须在婚前凑到位。",
                "kind": "setting",
                "evidence_ids": [],
                "basis": None,
            },
        ],
        "act1": {
            "id": "act1_male",
            "situation": [
                "订婚临近，父母已经拿出了能出的 10 万元。要凑齐约定的 18.8 万元彩礼，你还差 8.8 万元，婚房装修等款项也等着付。",
                "你只知道女方家会回礼，既不知道会退多少，也不确定钱什么时候能到你手里。",
                "你怕凑不齐会耽误婚事，也怕挪用装修款或借钱会挤压婚后能用的现钱。",
            ],
            "claim_ids": ["c_m1", "c_m5"],
            "options": [
                {
                    "id": "opt1_divert_decor",
                    "label": "先从婚房装修款里挪出 8.8 万元凑齐 18.8 万元，并把挪款情况如实告诉伴侣",
                    "change": {
                        "id": "chg_divert",
                        "description": (
                            "婚前凑齐了约定数额让订婚顺利推进，但婚房装修预算立刻出现 8.8 万元缺口，能否按期开工"
                            "完全取决于订婚回款能不能真正退到你手里。"
                        ),
                        "claim_ids": ["c_m1", "c_m3"],
                    },
                    "act2": {
                        "id": "act2_divert",
                        "situation": (
                            "订婚当天，女方母亲决定留下 2.8 万元，把 16 万元退给你的父母。父母把这笔回款交还给你。"
                            "另一边家里也在讨论婚后备着给孩子用的大额银行卡到底由谁随时支取。"
                        ),
                        "claim_ids": ["c_m1", "c_m6", "c_m2", "c_m3"],
                        "uses_change_id": "chg_divert",
                        "constraint": (
                            "此前挪用了装修款，此刻拿到实际退回来的可支配现金后，你可以决定是优先补回装修缺口并分账，"
                            "还是把备用资金继续留在他人名义管理、存在即时取用风险的卡里。"
                        ),
                        "options": [
                            {
                                "id": "opt2_divert_resume",
                                "label": "先把退回的资金补回婚房装修并留出可随时支取的小家庭应急账",
                                "ending": {
                                    "id": "end_m_resume",
                                    "result": (
                                        "装修得以如期推进，也没有新增婚前外债，双方家庭在各自知情的前提下完成了这笔资金周转。"
                                    ),
                                    "claim_ids": ["c_m6", "c_m3"],
                                    "still_unknown": [
                                        "若当时女方家回礼低于预期，装修延期的缓冲方案",
                                    ],
                                },
                            },
                            {
                                "id": "opt2_divert_card",
                                "label": "补完装修后把剩余大额家庭备用金留在长辈保管的银行卡里，暂不核对随时取现规则",
                                "ending": {
                                    "id": "end_m_card",
                                    "result": (
                                        "表面上保留了一笔名义备用款，但若日后孩子就医急需两万多元现钱且该卡未能即时取用，"
                                        "仍可能面临临时再去向亲友借钱的被动局面。"
                                    ),
                                    "claim_ids": ["c_m2", "c_m3", "c_m4"],
                                    "still_unknown": [
                                        "银行卡内实际可用余额与取现权限",
                                    ],
                                },
                            },
                        ],
                    },
                },
                {
                    "id": "opt1_borrow_debt",
                    "label": "不动原有装修预算，改靠向亲友借债三万多元勉强凑齐婚嫁开销，留待婚后工资还",
                    "change": {
                        "id": "chg_debt",
                        "description": (
                            "保住了装修预算按原节奏推进，但婚前背上了三万多元外债，婚后每月工资要在车贷、育儿"
                            "和婚前借款之间被长期切分。"
                        ),
                        "claim_ids": ["c_m2", "c_m4"],
                    },
                    "act2": {
                        "id": "act2_debt",
                        "situation": (
                            "婚后不久孩子检查治疗突然需要两万多元现钱。虽然家里曾把岳母称有 15 万元的银行卡留作备用，"
                            "但真要付款时卡里的钱未能即时取用，而你的工资已经在同时还车贷和婚前借的款。"
                        ),
                        "claim_ids": ["c_m2", "c_m4"],
                        "uses_change_id": "chg_debt",
                        "constraint": (
                            "因为婚前已背上三万多元债务且名义备用卡此刻取不出现钱，手头没有余钱垫付医疗费，"
                            "只能求助长辈应急或再度向外借债。"
                        ),
                        "options": [
                            {
                                "id": "opt2_debt_borrow",
                                "label": "接受岳母 5000 元应急，余下款项再让父亲借钱并由自己继续扛着工资还款",
                                "ending": {
                                    "id": "end_m_borrow",
                                    "result": (
                                        "孩子检查治疗得以凑齐费用，但老债未清又添新债，婚后很长一段时间的日常开支"
                                        "都被刚性还款压得喘不过气。"
                                    ),
                                    "claim_ids": ["c_m2", "c_m4"],
                                    "still_unknown": [
                                        "名义银行卡后续是否恢复取用及余额归属",
                                        "各项婚嫁支出的具体债务清偿周期",
                                    ],
                                },
                            },
                            {
                                "id": "opt2_debt_open",
                                "label": "当场向双方家人摊开每月还款缺口，要求暂停非必要开支并核实备用卡可支取方式",
                                "ending": {
                                    "id": "end_m_open",
                                    "result": (
                                        "把「名义上有钱」与「应急时拿不出钱」的落差摆到明面，迫使双方重新对齐家庭财务底账，"
                                        "但短时间内仍要先解决两万多元医疗款的临时拆借。"
                                    ),
                                    "claim_ids": ["c_m2", "c_m4"],
                                    "still_unknown": [
                                        "双方长辈对核实卡内余额及共同担责的反应",
                                    ],
                                },
                            },
                        ],
                    },
                },
            ],
        },
    }


def build_preview_ready_payload(
    *,
    stance_id: str,
    request_id: str = "preview-ready-01",
    material_version: str = "bride-price-checked-v1",
) -> Dict[str, Any]:
    """组装符合 schema_v1.json 的 ready 预览终态响应。"""
    if stance_id == "pay_first":
        game = _build_pay_first_game()
        game_id = "preview_game_female_perspective"
    elif stance_id == "renegotiate":
        game = _build_renegotiate_game()
        game_id = "preview_game_male_perspective"
    else:
        raise ValueError(f"unsupported preview stance_id: {stance_id!r}")

    sources = build_sources_index(game, _EVIDENCE_BY_ID)
    return make_ready_response(
        request_id=request_id,
        material_version=material_version,
        game_id=game_id,
        game=game,
        sources=sources,
    )


def build_preview_gap_payload(
    *,
    request_id: str = "gap-example-01",
    material_version: str = "single-excerpt-v1",
) -> Dict[str, Any]:
    """返回任务书 gap-example-01 对应的材料缺口样例终态响应。"""
    return make_insufficient_response(
        request_id=request_id,
        material_version=material_version,
        supported=[
            {
                "text": "收入中断后，她用这笔钱负担了一部分开支。",
                "evidence_ids": ["e1"],
            }
        ],
        gaps=[
            {
                "type": "perspective",
                "detail": "还缺当事人谈到婚前是谁提出金额、为什么当时希望给足的材料。",
                "impact": "现有自述写的是婚后怎样用钱，无法据此安排以婚前坚持该金额为出发点的第一幕。",
            }
        ],
        source_ids=["e1"],
    )


def build_preview_gap_sources() -> Dict[str, Dict[str, Any]]:
    """返回 gap-example-01 可回查片段索引，供页面渲染原回答链接。"""
    return {item["id"]: deepcopy(item) for item in GAP_EXAMPLE_01_INPUT["evidence"]}


ERROR_PREVIEW_CATALOG: Mapping[str, Dict[str, Any]] = {
    "configuration_error": {
        "code": "configuration_error",
        "retryable": False,
        "message": "服务端尚未配置模型密钥或模型标识无访问权限（如 OPENAI_API_KEY / MODEL_NAME）。",
    },
    "timeout": {
        "code": "timeout",
        "retryable": True,
        "message": "模型生成或独立复核请求超时，已保留你的首票与理由，可直接重试。",
    },
    "rate_limited": {
        "code": "rate_limited",
        "retryable": True,
        "message": "模型接口触发限流，请稍候片刻再重试本次生成。",
    },
    "provider_unavailable": {
        "code": "provider_unavailable",
        "retryable": True,
        "message": "模型服务暂时不可用或网络连接中断，已保留你的首票记录。",
    },
    "invalid_output": {
        "code": "invalid_output",
        "retryable": True,
        "message": "模型输出的 JSON 结构或分支来源校验未通过，未交付未校验剧本，可重新尝试生成。",
    },
}


def build_preview_error_payload(
    error_code: str,
    *,
    request_id: str = "preview-error-01",
    material_version: str = "bride-price-checked-v1",
) -> Dict[str, Any]:
    """返回符合 Version 1 契约的 error 预览终态响应。"""
    spec = ERROR_PREVIEW_CATALOG.get(error_code) or ERROR_PREVIEW_CATALOG["timeout"]
    return make_error_response(
        request_id=request_id,
        material_version=material_version,
        code=spec["code"],
        retryable=spec["retryable"],
        message=spec["message"],
    )


def get_preview_input_for_stance(
    stance_id: str,
    *,
    reason: Optional[str] = None,
    request_id: str = "preview-ready-01",
    material_version: str = "bride-price-checked-v1",
) -> Dict[str, Any]:
    """构造与预览样例对应的规范化输入包（供测试对照 schema/领域校验）。"""
    return {
        "request_id": request_id,
        "material_version": material_version,
        "question": deepcopy(HIGH_BRIDE_PRICE_BALLOT_QUESTION),
        "vote": {"stance_id": stance_id, "reason": reason},
        "evidence": deepcopy(HIGH_BRIDE_PRICE_EVIDENCE),
    }


PREVIEW_MODES: List[Dict[str, str]] = [
    {"id": "ready", "label": "完整两幕演练（四条路径）"},
    {"id": "gap", "label": "材料缺口页（gap-example-01）"},
    {"id": "configuration_error", "label": "配置错误页（configuration_error）"},
    {"id": "timeout", "label": "可重试错误页（timeout）"},
    {"id": "rate_limited", "label": "可重试错误页（rate_limited）"},
    {"id": "invalid_output", "label": "校验失败错误页（invalid_output）"},
]
