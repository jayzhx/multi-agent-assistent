"""通过已安装的美团 Skill 查询，并保守解析可核对的产品卡片。"""

import json
import os
import re
import shutil
import subprocess
import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

from backend.app.core.settings import get_settings


CHINA_TIME = timezone(timedelta(hours=8))
LINK = re.compile(r'(?<!!)\[(?P<label>[^\n]*?)\]\((?P<url>https?://[^\s)]+)\)')
PRICE = re.compile(r'(?:[¥￥]|人民币)\s*([\dXx＊*][\d,Xx＊*]*(?:\.[\dXx＊*]+)?)')
MARKDOWN_BOLD = re.compile(r'(?<![\dXx＊*])\*\*(?![\s*])([^*\n]+?)(?<!\s)\*\*(?!\*)')
STAY_TOTAL = re.compile(r'\d+\s*晚\s*(?:共|合计|总)|住宿总价|每间总价')
HOTEL_DATE = r'(?:\d{4}-\d{1,2}-\d{1,2}|(?:\d{4}年)?\d{1,2}月\d{1,2}日)'
FLIGHT_FEES = r'(?:税(?:费)?|机建(?:费)?|燃油(?:附加费|费)?|附加费)'
FLIGHT_FEES_INCLUDED = re.compile(
    r'含(?:全部)?税|税费(?:已含|全含)|含(?:机建(?:费)?[、和及与+＋/]?燃油|燃油(?:附加费|费)?[、和及与+＋/]?机建)')
FLIGHT_FEES_EXCLUDED = re.compile(
    rf'(?:不(?:包)?含|未(?:包)?含|仅含|只含|另计|另收|另付)\s*(?:全部)?{FLIGHT_FEES}|'
    rf'{FLIGHT_FEES}\s*(?:[:：]\s*)?(?:(?:需要|需|须|必须)\s*)?'
    r'(?:不含|未含|另计|另收|另付|额外(?:收费|支付)|另行(?:收取|支付))')
AIRPORTS = {
    '首都': 'PEK', '北京首都': 'PEK', '大兴': 'PKX', '北京大兴': 'PKX',
    '虹桥': 'SHA', '上海虹桥': 'SHA', '浦东': 'PVG', '上海浦东': 'PVG',
    '宝安': 'SZX', '深圳宝安': 'SZX', '白云': 'CAN', '广州白云': 'CAN',
    '双流': 'CTU', '成都双流': 'CTU', '天府': 'TFU', '成都天府': 'TFU',
    '萧山': 'HGH', '杭州萧山': 'HGH', '江北': 'CKG', '重庆江北': 'CKG',
    '咸阳': 'XIY', '西安咸阳': 'XIY', '禄口': 'NKG', '南京禄口': 'NKG',
    '高崎': 'XMN', '厦门高崎': 'XMN', '长水': 'KMG', '昆明长水': 'KMG',
    '美兰': 'HAK', '海口美兰': 'HAK', '凤凰': 'SYX', '三亚凤凰': 'SYX',
    '天河': 'WUH', '武汉天河': 'WUH', '黄花': 'CSX', '长沙黄花': 'CSX',
    '新郑': 'CGO', '郑州新郑': 'CGO', '胶东': 'TAO', '青岛胶东': 'TAO',
    '滨海': 'TSN', '天津滨海': 'TSN', '龙洞堡': 'KWE', '贵阳龙洞堡': 'KWE',
}


class MeituanQueryError(ValueError):
    pass


class MeituanTravelClient:
    def __init__(self, *, token=None, cli_path=None, node_path=None):
        settings = get_settings()
        self.token = token if token is not None else settings.MEITUAN_HT_TOKEN
        self.node_path = node_path or shutil.which('node')
        self.cli_path = cli_path or settings.MEITUAN_CLI_PATH or self.find_cli()

    def find_cli(self):
        if self.node_path:
            roots = [Path(self.node_path).parent, Path(os.environ.get('APPDATA', '')) / 'npm']
            for root in roots:
                candidate = root / 'node_modules/@meituan-travel/ht-ai/dist/index.js'
                if candidate.is_file():
                    return str(candidate)
        return ''

    def query(self, query, *, city):
        if not self.token:
            raise MeituanQueryError('美团查询尚未配置，请在服务端设置 MEITUAN_HT_TOKEN。')
        if not self.node_path or not self.cli_path or not Path(self.cli_path).is_file():
            raise MeituanQueryError('美团 Skill 尚未就绪，请配置 Node 和 MEITUAN_CLI_PATH。')
        environment = {**os.environ, 'MEITUAN_HT_TOKEN': self.token, 'MEITUAN_RAW_JSON': '1'}
        arguments = [self.node_path, self.cli_path, '-o', 'json', 'query', '--city', city,
                     '--query', query, '--origin-query', query, '--channel', 'meituan-developer']
        try:
            result = subprocess.run(arguments, env=environment, capture_output=True, text=True,
                                    encoding='utf-8', errors='replace', timeout=125, shell=False)
        except subprocess.TimeoutExpired as error:
            raise MeituanQueryError('美团查询超时，请稍后重试。') from error
        except OSError as error:
            raise MeituanQueryError('无法启动美团查询程序，请检查服务端配置。') from error
        if result.returncode == 3:
            raise MeituanQueryError('美团鉴权失败，请检查服务端 Token 配置。')
        if result.returncode:
            raise MeituanQueryError('美团查询未完成，请调整条件或稍后重试。')
        try:
            response = json.loads(result.stdout)
        except (ValueError, TypeError) as error:
            raise MeituanQueryError('美团返回格式无法识别，请稍后重试。') from error
        if not isinstance(response, dict) or response.get('status') != 'success':
            raise MeituanQueryError('美团查询失败，请稍后重试。')
        text = response.get('data')
        if not isinstance(text, str) or not text.strip():
            raise MeituanQueryError('美团暂无匹配结果，请调整查询条件。')
        return text.replace('</answer>', '').strip()


def clean_label(value):
    return re.sub(r'[\\*`]', '', value).strip()


def airport_code(value):
    value = re.sub(r'[·\s]', '', value).replace('国际机场', '').replace('机场', '')
    if re.fullmatch(r'[A-Z]{3}', value):
        return value
    return AIRPORTS.get(value)


def money_value(value):
    try:
        amount = Decimal(str(value).replace(',', ''))
        if not amount.is_finite() or amount <= 0 or amount >= Decimal('10000000000') or amount != amount.quantize(Decimal('0.01')):
            return None
        return format(amount, '.2f')
    except InvalidOperation:
        return None


def card_price(text):
    prices = PRICE.findall(text)
    reasons = []
    if any(re.search(r'[Xx＊*]', price) for price in prices):
        reasons.append('价格已脱敏，不能推算下单金额。')
    if re.search(r'(?:[¥￥]\s*[\d,.]+\s*起|起价|低至|参考价)', text):
        reasons.append('仅提供起价或参考价，需要明确报价。')
    numeric = {money_value(price) for price in prices if not re.search(r'[Xx＊*]', price)} - {None}
    if len(numeric) > 1:
        reasons.append('同一候选项存在冲突价格。')
    if not prices or not numeric:
        reasons.append('缺少明确的数值报价。')
    return next(iter(numeric)) if len(numeric) == 1 else None, reasons


def hotel_stay_reasons(text, details, basis):
    if not details['checkin_date'] or not details['checkout_date']:
        return ['请补充入住和退房日期后重新查询。']
    start, end = (date.fromisoformat(details[key]) for key in ('checkin_date', 'checkout_date'))
    nights = [int(value) for value in re.findall(r'(?<![\d:.])(\d+)\s*晚', text)]
    periods = re.findall(rf'({HOTEL_DATE})\s*(?:至|到|→|~|～|—|–|-)\s*({HOTEL_DATE})', text)
    dates = [[], []]
    for index, (role, expected) in enumerate(zip(('入住', '退房'), (start, end))):
        dates[index].extend(period[index] for period in periods)
        dates[index].extend(before or after for before, after in re.findall(
            rf'({HOTEL_DATE})\s*{role}(?!人|客)|{role}(?:日期|时间)?\s*[:：]?\s*({HOTEL_DATE})', text))
        for source_date in dates[index]:
            parts = [int(part) for part in re.findall(r'\d+', source_date)]
            if parts[-2:] != [expected.month, expected.day] or (len(parts) == 3 and parts[0] != expected.year):
                return ['来源标明的入住或退房日期与查询条件不一致，请重新查询。']
    if any(value != (end - start).days for value in nights):
        return ['来源标明的入住晚数与查询条件不一致，请重新查询。']
    if basis == 'per_room_stay' and not nights and not all(dates):
        return ['住宿总价缺少可核对的入住晚数或起止日期。']
    return []


def transport_details(label, product_type, query):
    details = {}
    number = re.search(r'([A-Z0-9]{2}\d{3,4})' if product_type == 'flight' else r'\b([GDCZTKLSY]?\d{1,5})\b', label)
    route = re.search(r'([\u4e00-\u9fffA-Z·]+)\s*[→至]\s*([\u4e00-\u9fffA-Z·]+)', label)
    if number:
        details['flight_no' if product_type == 'flight' else 'train_no'] = number[1]
    if route:
        if product_type == 'flight':
            details.update(departure_airport=airport_code(route[1]), arrival_airport=airport_code(route[2]),
                           departure_name=route[1], arrival_name=route[2])
        else:
            details.update(departure_station=route[1], arrival_station=route[2])
    seat = re.search(r'(头等舱|商务舱|超级经济舱|经济舱)' if product_type == 'flight' else
                     r'(商务座|特等座|一等座|二等座|高级软卧|软卧|硬卧|软座|硬座|无座)', label)
    if seat:
        details['cabin_class' if product_type == 'flight' else 'seat_type'] = seat[1]
    dates = re.findall(r'\d{4}-\d{1,2}-\d{1,2}', label)
    short_date = re.search(r'(?<!\d)(\d{1,2})\.(\d{1,2})(?!\d)', label)
    departure_date = dates[0] if dates else query.get('departure_date')
    if not departure_date and query.get('start_time'):
        departure_date = str(query['start_time'])[:10]
    if short_date and departure_date:
        try:
            day = date.fromisoformat(departure_date)
            departure_date = date(day.year, int(short_date[1]), int(short_date[2])).isoformat()
        except ValueError:
            departure_date = None
    times = re.findall(r'\b(\d{1,2}:\d{2})\b', label)
    if departure_date and len(times) >= 2:
        try:
            start = datetime.fromisoformat(f'{departure_date}T{times[0]}:00').replace(tzinfo=CHINA_TIME)
            arrival_date = dates[1] if len(dates) > 1 else departure_date
            end = datetime.fromisoformat(f'{arrival_date}T{times[1]}:00').replace(tzinfo=CHINA_TIME)
            if re.search(r'(?:\+1|次日|翌日)', label):
                end += timedelta(days=1)
            if end > start:
                details.update(scheduled_departure=start.isoformat(), scheduled_arrival=end.isoformat())
        except ValueError:
            pass
    if product_type == 'train' and number:
        details['train_type'] = {'G': '高铁', 'D': '动车', 'C': '城际'}.get(number[1][0], '火车')
    return details


def route_matches(details, product_type, query):
    seat_field = 'cabin_class' if product_type == 'flight' else 'seat_type'
    if query.get(seat_field) and details.get(seat_field) != query[seat_field]:
        return False
    for request, name in (('departure', 'departure'), ('arrival', 'arrival')):
        expected = query.get(request)
        if not expected:
            continue
        actual = details.get(name + ('_station' if product_type == 'train' else '_name'), '')
        if product_type == 'flight' and airport_code(expected):
            if airport_code(expected) != details.get(name + '_airport'):
                return False
        elif str(expected).removesuffix('市').removesuffix('站') not in actual:
            return False
    start = details.get('scheduled_departure', '')
    if query.get('departure_date') and start and start[:10] != query['departure_date']:
        return False
    for key, comparison in (('start_time', lambda a, b: a < b), ('end_time', lambda a, b: a > b)):
        if query.get(key) and start:
            bound = datetime.fromisoformat(str(query[key]))
            if bound.tzinfo is None:
                bound = bound.replace(tzinfo=CHINA_TIME)
            if comparison(datetime.fromisoformat(start), bound):
                return False
    return True


def normalize_results(raw_text, product_type, query, *, now=None):
    now = now or datetime.now(timezone.utc)
    candidates = []
    matches = list(LINK.finditer(raw_text))
    intro = clean_label(raw_text[:matches[0].start()]) if product_type == 'hotel' and matches else ''
    for index, match in enumerate(matches):
        label = clean_label(match['label'])
        if any(word in label for word in ('其他符合', '更多结果', '查看全部')):
            continue
        # 仅以当前卡片为报价依据，不用后文生成的解释还原脱敏价格。
        line_end = raw_text.find('\n', match.end())
        next_start = matches[index + 1].start() if index + 1 < len(matches) else len(raw_text)
        end = min(line_end if line_end >= 0 else len(raw_text), next_start)
        card = MARKDOWN_BOLD.sub(r'\1', match['label']) + ' ' + MARKDOWN_BOLD.sub(r'\1', raw_text[match.end():end])
        card = card.replace(r'\*', '*')
        price, reasons = card_price(card)
        evidence = clean_label(raw_text[match.start():end])
        if product_type in ('flight', 'train'):
            details = transport_details(label, product_type, query)
            identity = 'flight_no' if product_type == 'flight' else 'train_no'
            if identity not in details:
                continue
            if not route_matches(details, product_type, query):
                continue
            fields = [identity, 'scheduled_departure', 'scheduled_arrival']
            fields += ['departure_airport', 'arrival_airport', 'cabin_class'] if product_type == 'flight' else ['departure_station', 'arrival_station', 'seat_type']
            if any(not details.get(field) for field in fields):
                reasons.append('缺少完整班次、站点、日期时间或舱席信息。')
            if product_type == 'flight' and (not FLIGHT_FEES_INCLUDED.search(evidence) or FLIGHT_FEES_EXCLUDED.search(evidence)):
                reasons.append('航班税费口径未明确。')
            basis = 'per_person'
            if re.search(r'\d+人(?:共|合计)|多人总价', evidence) and not re.search(r'每人|每位', evidence):
                reasons.append('需要明确每人票价，不能将多人总价重复计费。')
        else:
            room = bool(query.get('hotel_name')) and bool(re.search(r'房|套间|别墅|榻榻米', label))
            hotel_match = re.search(r'酒店名称[^：:\n]*[：:]\s*([^\n]+)', raw_text)
            hotel_name = query.get('hotel_name') or (clean_label(hotel_match[1]) if hotel_match else label)
            details = {'hotel_name': hotel_name, 'location': query.get('location') or query.get('city', ''),
                       'room_type': label if room else '', 'rate_plan': label if room else '',
                       'checkin_date': query.get('checkin_date'), 'checkout_date': query.get('checkout_date'),
                       'adult_count': query.get('adult_count', 1), 'child_count': query.get('child_count', 0)}
            basis = 'per_room_stay' if STAY_TOTAL.search(card) else 'per_room_night'
            if not room:
                reasons.append('请先查看并选择具体房型套餐。')
            reasons.extend(hotel_stay_reasons(intro + '\n' + clean_label(card), details, basis))
            if basis == 'per_room_night' and not re.search(r'每晚|每间每晚|/晚|/间夜|每间夜', evidence):
                reasons.append('酒店报价的间夜或总价口径未明确。')
            if query.get('room_count', 1) > 1 and not re.search(r'每间|单间|/间', evidence):
                reasons.append('多间房查询需要明确每间报价，不能推算整单价格。')
            if query.get('hotel_name') and hotel_match and query['hotel_name'] not in clean_label(hotel_match[1]):
                reasons.append('返回的酒店名称与所选酒店不一致。')
            if not details['location']:
                reasons.append('缺少酒店所在城市。')
        candidates.append({'candidate_id': uuid.uuid4().hex, 'product_type': product_type, 'title': label,
                           'source_url': match['url'], 'raw_price': '、'.join(PRICE.findall(card)),
                           'price': price, 'price_basis': basis, 'bookable': not reasons,
                           'blocking_reasons': reasons, 'details': details, 'evidence': evidence})
    return {'search_id': uuid.uuid4().hex, 'product_type': product_type, 'source': 'meituan',
            'queried_at': now.isoformat(), 'expires_at': (now + timedelta(seconds=get_settings().MEITUAN_QUOTE_TTL)).isoformat(),
            'raw_text': raw_text, 'query': query, 'candidates': candidates[:20]}
