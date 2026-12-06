"""本地联调使用的已核对输入材料包（只含问题、首票与带出处片段，不含剧情示例）。"""

from __future__ import annotations

from copy import deepcopy
from typing import Any, Dict, List

HIGH_BRIDE_PRICE_QUESTION: Dict[str, Any] = {
    "url": "https://www.zhihu.com/question/1905619148186317842",
    "title": "18.8万的彩礼真的很过分吗？",
    "ballot_prompt": "哪怕女方家说明之后会回礼或退还，但婚前凑齐彩礼要挪用装修款或四处借钱，你更站哪一边？",
    "stances": [
        {
            "id": "pay_first",
            "label": "既然说好会回礼退还，婚前就该按约定先凑齐",
        },
        {
            "id": "renegotiate",
            "label": "凑钱要挪装修款或借债，哪怕会退还也该先重谈",
        },
    ],
}

HIGH_BRIDE_PRICE_EVIDENCE: List[Dict[str, Any]] = [
    {
        "id": "e1",
        "url": "https://www.zhihu.com/question/2018156788000798206/answer/2083212829167973263",
        "attribution": "男方，酒心糖三角",
        "account_id": "household-male-1",
        "kind": "checked_paraphrase",
        "text": "父母愿出10万元，他从婚房装修款中挪出8.8万元凑齐18.8万元，并把挪款告诉伴侣。当时只知道会回礼、不知道具体数额；订婚时女方母亲留下2.8万元，将16万元退给男方父母，父母把回款交给他，装修得以如期进行。",
        "time_note": "筹款挪用装修款时只知道会回礼、不知道数额；订婚当天才知道具体退还16万元。",
        "limits": "作者对女方家表示感谢；最终净支出不同于婚前必须凑齐的金额，未披露其他个人存款。",
    },
    {
        "id": "e2",
        "url": "https://www.zhihu.com/question/452591842",
        "attribution": "女方，《爸爸说要58.8w彩礼，要多了吗？》题主",
        "account_id": "household-female-1",
        "kind": "checked_paraphrase",
        "text": "父亲提出58.8万元彩礼。她向男方家说明这笔钱会还给男方父母，女方家另给小家庭8.8万元。第二次见面时她再次说明安排，对方仍表示借不到这么多。男方家让她「懂事」的态度令她介意；她写到自己原想在28岁结婚，如今已开始犹豫。",
        "time_note": "第一次已说明退还安排，第二次见面后对方仍表示借不到这么多。",
        "limits": "金额由父亲提出，题主明确表示自己也不清楚父亲为何定这个数；退还承诺无法消除男方当下的筹款困难。",
    },
    {
        "id": "e3",
        "url": "https://www.zhihu.com/question/1915861316435935525",
        "attribution": "女方，《我是女生，彩礼钱想自己存着求个保障》题主",
        "account_id": "household-female-2",
        "kind": "checked_paraphrase",
        "text": "恋爱期间大部分工资交男友管理，个人日常支付也依赖对方。谈婚时她想单独存放彩礼，男友希望用于装修或买车。双方一度谈好调整已有存款（接近一万元）的保管方式，但一直未落实；再谈时男友想修改条件，她不同意，此时她手上只剩几百元，面临继续谈或分开的选择。",
        "time_note": "先谈好调整已有存款保管方式但未落实，再谈时男友想改条件，此时她手上只剩几百元。",
        "limits": "文中接近一万元是已有存款而非彩礼金额；彩礼金额未交代，关系后续未知。",
    },
    {
        "id": "e4",
        "url": "https://zhuanlan.zhihu.com/p/376830879",
        "attribution": "女方，刘艺婷",
        "account_id": "household-female-3",
        "kind": "checked_paraphrase",
        "text": "她自述结婚时收了10万元彩礼，婚后原本仍有工作，怀孕辞职后开始用这笔钱补家用、付产检，又转给丈夫5万元备生产。写文时她孕37周，所剩现金和谁来分担支出成了眼前的难题；她担心以后独自带孩子如何找工作，向网友询问怎样与家人谈钱。",
        "time_note": "婚后原本有工作，怀孕辞职后用该笔钱补家用与产检，写文时孕37周。",
        "limits": "原文没有说她婚前主动要求10万元；生育后能否就业是当时的担忧而非确定结局。",
    },
    {
        "id": "e5",
        "url": "https://zhuanlan.zhihu.com/p/260775299",
        "attribution": "男方，路人",
        "account_id": "household-male-2",
        "kind": "checked_paraphrase",
        "text": "婚前同时有彩礼12万元及房、车、装修等开支，他自述结婚时借了3万多。婚后他提议把岳母称有15万元的银行卡留给妻子，准备给孩子用。孩子检查治疗花费两万多时，卡里的钱未能即时取用；岳母出了5000元应急，余款由父亲借钱和他自己筹措，后来工资还要同时承担车贷、育儿和还款。",
        "time_note": "婚前借了3万多并留下名义银行卡，孩子治疗需用钱时发现卡内款项未能即时取用。",
        "limits": "各项婚嫁支出的具体债务份额不详；未核实卡内实际余额。",
    },
]

GAP_EXAMPLE_01_INPUT: Dict[str, Any] = {
    "request_id": "gap-example-01",
    "material_version": "single-excerpt-v1",
    "question": {
        "url": "https://www.zhihu.com/question/1905619148186317842",
        "title": "18.8万的彩礼真的很过分吗？",
        "ballot_prompt": "婚前凑齐约定金额有困难时，你倾向先给足，还是重新谈？",
        "stances": [
            {"id": "pay", "label": "先给足"},
            {"id": "talk", "label": "重新谈"},
        ],
    },
    "vote": {
        "stance_id": "talk",
        "reason": "我想理解为什么有人会在婚前坚持一个具体金额。",
    },
    "evidence": [
        {
            "id": "e1",
            "url": "https://zhuanlan.zhihu.com/p/376830879",
            "attribution": "刘艺婷",
            "account_id": "household-1",
            "kind": "checked_paraphrase",
            "text": "她自述结婚时收了十万元彩礼，怀孕辞职后用这笔钱补家用和付产检。",
        }
    ],
}


def get_preset_input(name: str) -> Dict[str, Any]:
    """按预设名返回一份全新的输入材料包副本。"""
    if name == "high-bride-price-pay":
        return {
            "request_id": "debut-bride-price-pay-v1",
            "material_version": "bride-price-checked-v1",
            "question": deepcopy(HIGH_BRIDE_PRICE_QUESTION),
            "vote": {"stance_id": "pay_first", "reason": None},
            "evidence": deepcopy(HIGH_BRIDE_PRICE_EVIDENCE),
        }
    if name == "high-bride-price-talk":
        return {
            "request_id": "debut-bride-price-talk-v1",
            "material_version": "bride-price-checked-v1",
            "question": deepcopy(HIGH_BRIDE_PRICE_QUESTION),
            "vote": {"stance_id": "renegotiate", "reason": None},
            "evidence": deepcopy(HIGH_BRIDE_PRICE_EVIDENCE),
        }
    if name == "high-bride-price-gap":
        return {
            "request_id": "debut-bride-price-gap-v1",
            "material_version": "bride-price-single-e4-v1",
            "question": deepcopy(HIGH_BRIDE_PRICE_QUESTION),
            "vote": {
                "stance_id": "renegotiate",
                "reason": "我想理解为什么有人会在婚前坚持把约定金额先给足。",
            },
            "evidence": [deepcopy(HIGH_BRIDE_PRICE_EVIDENCE[3])],
        }
    if name == "gap-example-01":
        return deepcopy(GAP_EXAMPLE_01_INPUT)
    raise KeyError(f"unknown preset: {name!r}")


PRESET_NAMES = (
    "high-bride-price-pay",
    "high-bride-price-talk",
    "high-bride-price-gap",
    "gap-example-01",
)
