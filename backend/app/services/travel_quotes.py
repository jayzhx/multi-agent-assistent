"""服务端报价快照签名，阻止模型或浏览器改写已确认的金额。"""

import hashlib
import hmac
import json
import os
from decimal import Decimal, InvalidOperation

from backend.app.core.settings import get_settings


def snapshot_digest(payload):
    # 复用应用配置的服务端密钥，签名中不包含凭据本身。
    get_settings()
    secret = os.environ.get('WEB_APP_SECRET_KEY', 'dev-web-app-secret')
    body = json.dumps({key: value for key, value in payload.items() if key != '_signature'},
                      ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hmac.new(('travel-booking:' + secret).encode(), body.encode(), hashlib.sha256).hexdigest()


def seal_booking_snapshot(payload):
    snapshot = dict(payload)
    snapshot['_signature'] = snapshot_digest(snapshot)
    return snapshot


def validate_booking_snapshot(snapshot, *, user_id, product_type, product_id):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('_signature'), str):
        raise ValueError('缺少有效的服务端报价快照，请重新选择产品并提交审批。')
    if not hmac.compare_digest(snapshot['_signature'], snapshot_digest(snapshot)):
        raise ValueError('报价快照已变化，请重新确认并提交审批。')
    if (snapshot.get('source') not in ('meituan', 'rolling') or snapshot.get('is_simulated') is not True
            or snapshot.get('user_id') != user_id or snapshot.get('product_type') != product_type
            or snapshot.get('product_id') != product_id):
        raise ValueError('报价快照不属于当前用户或产品。')
    if snapshot['source'] == 'rolling' and (product_type != 'hotel'
            or snapshot.get('pricing_mode') != 'average_price_simulation'
            or not snapshot.get('rolling_hotel_id') or not snapshot.get('rolling_rate_plan_id')):
        raise ValueError('Rolling 酒店快照缺少所选套餐或本地模拟计价依据。')
    try:
        amounts = [Decimal(str(snapshot[key])) for key in ('unit_price', 'total_amount')]
        if any(not amount.is_finite() or amount <= 0 or amount >= Decimal('10000000000')
               or amount != amount.quantize(Decimal('0.01')) for amount in amounts):
            raise ValueError('报价金额须为有效范围内、精确到分的正数。')
    except (KeyError, InvalidOperation, TypeError) as error:
        raise ValueError('报价金额不完整，请重新查询。') from error
    return snapshot
