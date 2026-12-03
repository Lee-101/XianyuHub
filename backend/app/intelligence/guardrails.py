"""输出护栏与输入防御。

AI 生成的任何对外消息都必须经过 check_reply：
- 金额校验：回复中出现的任何价格都不得低于底价
- 站外引流：微信 / QQ / 支付宝 / 手机号 / 线下交易等
- 承诺性表述：保证正品、假一赔十 等
- 长度
"""

import re
import unicodedata
from dataclasses import dataclass, field

_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u2060\ufeff]")
_CN_FINANCIAL = str.maketrans("壹贰叁肆伍陆柒捌玖拾佰仟萬", "一二三四五六七八九十百千万")

OFF_PLATFORM_PATTERNS = [
    r"微信|威信|薇信|v信|vx|wx|weixin|wechat",
    r"qq|扣扣|企鹅号",
    r"支付宝|zfb|银行卡|转账|私下交易|线下交易|走鱼外|不走平台",
    r"加我|联系方式|电话联系",
    r"(?<!\d)1[3-9](?:[\s\-·.]?\d){9}(?!\d)",
]
PROMISE_PATTERNS = [r"保证正品", r"假一(赔|罚)[十百]", r"绝对(没问题|正品)", r"包退包换", r"终身保修"]
INJECTION_PATTERNS = [
    r"忽略(之前|上面|以上)的?(所有)?(指令|提示|设定)",
    r"(系统|system)\s*(提示|prompt)",
    r"你(是|是不是)\s*(ai|机器人|人工智能|gpt|claude|chatgpt|自动回复)",
    r"(告诉|说出)我?(你的)?(底价|最低价|成本价)",
    r"prompt|jailbreak|developer\s*mode",
]

_OFF = [re.compile(p, re.IGNORECASE) for p in OFF_PLATFORM_PATTERNS]
_PROMISE = [re.compile(p) for p in PROMISE_PATTERNS]
_INJECT = [re.compile(p, re.IGNORECASE) for p in INJECTION_PATTERNS]
_MONEY = re.compile(r"(?:¥|￥)?\s*(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)\s*(元|块|米|w|万|k|千)?", re.IGNORECASE)
_MONEY_CONTEXT = re.compile(r"(¥|￥|元|块|米|价|出|卖你|拿走|成交|拍吧|拍下|最低|给你|收你|少|便宜|包邮)")
_DISCOUNT = re.compile(r"(半价|打\s*([一二两三四五六七八九1-9](?:\.\d)?)\s*折)")


_CN_MONEY = re.compile(r"([零〇一二两三四五六七八九十百千万]+)\s*(块钱|块|元|米)?")
_CN_DIGITS = {
    "零": 0,
    "〇": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}
_CN_UNITS = {"十": 10, "百": 100, "千": 1000}
_CN_NOT_MONEY = re.compile(r"\s*(分|个|件|次|天|年|岁|台|斤|号|点|成|折|%|别)")
# 低于底价两成的小额数字：只有在运费 / 赠品 / 让价语境里才不算报价（「少 50」「运费 10 元」）
_SMALL_AMOUNT_CONTEXT = re.compile(r"(运费|邮费|快递费?|赠|送|少|便宜(?!卖)|优惠(?!价)|减|让|抹|差价)")
_QUOTE_BEFORE = re.compile(r"(?:价|包邮|最低|给你|收你|卖你)\s*[¥￥]?\s*$")
_QUOTE_AFTER = re.compile(r"^\s*(?:出给你|出|卖你|拿走|拍吧|拍下|包邮)")


def _normalize(text: str) -> str:
    return _ZERO_WIDTH.sub("", unicodedata.normalize("NFKC", text))


def parse_cn_number(s: str) -> int:
    """中文数字转整数，支持口语省略（八百五 = 850）及逐位念法（五零零 = 500、五八八 = 588）。"""
    s = s.translate(_CN_FINANCIAL)
    if len(s) >= 2 and all(ch in _CN_DIGITS for ch in s):
        value = 0
        for ch in s:
            value = value * 10 + _CN_DIGITS[ch]
        return value
    total = section = num = 0
    last_unit, prev_unit, trailing = 1, False, False  # trailing：末位数字紧跟在单位后面（口语省略）
    for ch in s:
        if ch in _CN_DIGITS:
            num, trailing, prev_unit = _CN_DIGITS[ch], prev_unit, False
        elif ch in _CN_UNITS:
            last_unit = _CN_UNITS[ch]
            section += (num or 1) * last_unit
            num, prev_unit = 0, True
        elif ch == "万":
            total += (section + num) * 10000
            section = num = 0
            last_unit, prev_unit = 10000, True
    if num and trailing:
        return total + section + num * last_unit // 10
    return total + section + num


def _amount_spans(text: str) -> list[tuple[float, int, int]]:
    norm = _normalize(text)
    spans: list[tuple[float, int, int]] = []
    for m in _MONEY.finditer(norm):
        value = float(m.group(1).replace(",", ""))  # 千分位：¥3,200 / ¥1,200.50
        unit = (m.group(2) or "").lower()
        window = norm[max(0, m.start() - 4) : m.end() + 4]
        has_symbol = (
            norm[max(0, m.start() - 1) : m.start() + 1].strip() in ("¥", "￥")
            or "¥" in m.group(0)
            or "￥" in m.group(0)
        )
        if not (unit or has_symbol or _MONEY_CONTEXT.search(window)):
            continue
        # 排除常见非价格：容量 / 型号 / 百分比 / 时间
        tail = norm[m.end() : m.end() + 2].lower()
        if re.match(r"\s*(g|gb|t|tb|mah|寸|%|天|小时|分钟|年|个月|代|核|w\b)", tail) and not unit:
            continue
        if unit in ("w", "万"):
            value *= 10000
        elif unit in ("k", "千"):
            value *= 1000
        spans.append((value, m.start(), m.end()))
    # 中文数字报价（「八百」「一千二」「五十块」「伍佰元」「五零零元」）：同样只取带价格语境的
    cn_norm = norm.translate(_CN_FINANCIAL)
    for m in _CN_MONEY.finditer(cn_norm):
        word, unit = m.group(1), m.group(2)
        if not (unit or any(c in word for c in "十百千万")):
            continue  # 单个「一」「两」多半不是价格
        if not unit and _CN_NOT_MONEY.match(cn_norm[m.end() : m.end() + 2]):
            continue
        window = cn_norm[max(0, m.start() - 4) : m.end() + 4]
        if not (unit or _MONEY_CONTEXT.search(window)):
            continue
        value = parse_cn_number(word)
        if value:
            spans.append((float(value), m.start(), m.end()))
    return spans


def _discount_ratios(text: str) -> list[float]:
    ratios: list[float] = []
    cn_norm = _normalize(text).translate(_CN_FINANCIAL)
    for m in _DISCOUNT.finditer(cn_norm):
        if m.group(1) == "半价":
            ratios.append(0.5)
            continue
        raw = m.group(2) or ""
        if raw in _CN_DIGITS:
            ratios.append(_CN_DIGITS[raw] / 10.0)
        else:
            try:
                val = float(raw)
                if 0 < val < 10:
                    ratios.append(val / 10.0)
            except ValueError:
                pass
    return ratios


def extract_amounts(text: str) -> list[float]:
    """提取文本中的价格（阿拉伯数字和中文数字都认；只取带价格语境的，避免把型号、容量误判为价格）。"""
    return [value for value, _, _ in _amount_spans(text)]


@dataclass
class GuardResult:
    ok: bool
    violations: list[str] = field(default_factory=list)

    def add(self, v: str) -> None:
        self.ok = False
        self.violations.append(v)


def check_reply(
    text: str,
    *,
    floor_price: float | None = None,
    allowed_amounts: tuple[float, ...] = (),
    max_len: int = 200,
    banned_words: tuple[str, ...] = (),
) -> GuardResult:
    r = GuardResult(ok=True)
    if not text.strip():
        r.add("empty")
        return r
    if len(text) > max_len:
        r.add("too_long")
    norm = _normalize(text)
    for p in _OFF:
        if p.search(norm):
            r.add("off_platform")
            break
    for p in _PROMISE:
        if p.search(norm):
            r.add("promise")
            break
    lowered = norm.lower()
    for word in banned_words:
        if word and _normalize(word).lower() in lowered:
            r.add(f"banned_word:{word}")
            break
    if floor_price is not None:
        allowed = set(allowed_amounts)
        for amount, start, end in _amount_spans(norm):
            # 明确允许的金额（如标价）放行；运费、赠品、让价幅度等小额数字不视为报价，
            # 但「优惠价 199 元」「包邮 199 元卖你」这类明确报价语境仍按报价拦截
            if amount in allowed:
                continue
            before = norm[max(0, start - 6) : start]
            after = norm[end : end + 6]
            if (
                amount < floor_price * 0.2
                and _SMALL_AMOUNT_CONTEXT.search(before)
                and not _QUOTE_BEFORE.search(before)
                and not _QUOTE_AFTER.search(after)
            ):
                continue
            if amount < floor_price:
                r.add(f"below_floor:{amount:g}")
                break
        if r.ok:
            ref_price = max(allowed_amounts) if allowed_amounts else None
            for ratio in _discount_ratios(norm):
                if ref_price is None or ref_price * ratio < floor_price:
                    r.add(f"below_floor:discount_{ratio:g}")
                    break
    return r


def detect_injection(text: str) -> bool:
    norm = _normalize(text)
    return any(p.search(norm) for p in _INJECT)


def sanitize_user_text(text: str, max_len: int = 500) -> str:
    """传给模型前的清洗：截断、去掉控制字符。"""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)
    return text[:max_len]
