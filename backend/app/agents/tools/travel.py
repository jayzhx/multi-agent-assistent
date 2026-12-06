"""美团交通、Rolling 酒店查询及共用预订草稿工具。"""

import asyncio
import json
from typing import Optional

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from backend.app.services.travel_selection import (
    TravelSelectionService, public_draft, public_result, search_travel,
)


TRAVEL_INSTRUCTIONS = (
    "\n外部出行查询与模拟订单规则：航班和火车使用美团 Skill；酒店搜索和房型查价使用 Rolling MCP。结果仅是查询时的参考信息。"
    "候选 search_id/candidate_id 不是本地产品编号，也不是订单编号。用户选中后先调用 prepare_travel_booking，"
    "使用返回的 product_id、draft_id、revision；酒店仅有酒店名时先用 search_hotel_rooms 查具体房型套餐。"
    "交通必须补充所有乘客姓名数组 passengers；高铁火车还必须补充与姓名一一对应的联系电话数组 passenger_phones，不得编造联系方式。"
    "酒店补充入住退房日期、room_count、adult_count、child_count 和 guest_names。"
    "可通过 prepare_travel_booking 的 details 补充；报价相关条件变化后需重新查询。"
    "脱敏价、起价、冲突价、资料不全及过期报价不得自行补价或提交审批。"
    "草稿 ready=true 后先向用户展示总额和本地模拟订单说明，只有用户明确确认提交后才调用 book_flight/book_train/book_hotel，"
    "传入草稿对应产品编号及 draft_id、draft_revision（等于草稿 revision），酒店同时传完整日期、数量和入住人。"
    "改签时先查询并准备新草稿，再以正式 order_id 调用修改工具并传入新草稿编号和版本。"
    "所有预订、修改和取消仍须审批；成功后仅生成本地模拟记录，不代表真实锁票、锁房、付款或出票。"
    "对于儿童、婴儿等不同票价，未取得明确报价时不推算成人票折扣。"
)


LOCAL_HOTEL_INSTRUCTIONS = (
    "\n酒店查询与本地订单规则（优先于旧版酒店查询与草稿限制）："
    "酒店一律先用 search_hotels 调用 Rolling MCP，不再用美团 Skill 查询酒店。"
    "place 按城市加国家或地点加城市填写，例如深圳 中国、龙华区 深圳，并传对应 place_type。"
    "Rolling 的 adult_count、child_count 是每间房人数；多间房人数分配不同时先确认，儿童需传每间房 child_ages 年龄数组。"
    "搜索只给最低均价，必须通过 search_hotel_rooms 选择具体房型套餐，再用 prepare_travel_booking 准备草稿。"
    "明确展示所选房型均价、晚数、房间数及服务端计算的本地模拟总额；均价可能取整，税费和供应商最终成交价未确认。"
    "is_on_request 仅表示供应商需确认，不阻止本地模拟下单，但不得宣称已经锁房。"
    "Rolling 无可用房型且用户明确同意使用本地目录时，才调用 search_local_hotels 查询本地有价产品，"
    "传入用户已明确的 location、checkin_date、checkout_date、房间数和人数，预算传 max_price（每间每晚）。"
    "不要要求用户重复提供已经明确的日期，也不要反复用相同条件查询无可用结果的接口。"
    "用户指定酒店或房型时，必须分别传 hotel_name、room_type；本地无同款就如实说明，取得用户同意更换后才能推荐其他酒店，"
    "不得放宽城市或行政区，不得将其他酒店或房型的价格填到原 Rolling 候选上。"
    "本地目录结果必须标明本地目录模拟报价、非供应商实时价格，展示工具返回的产品 id、每间每晚 price、日期、房间数和 total_amount，"
    "不能将历史采集价描述成实时成交价。"
    "本地目录产品不使用外部候选编号或 prepare_travel_booking；用户选定、补齐 guest_names 并明确确认总额及提交后，"
    "用本地 id 作为 hotel_id，连同日期、room_count、adult_count、child_count、guest_names 调用 book_hotel 进入现有审批。"
    "Rolling 和美团来源产品仍必须使用有效报价草稿，不能借本地目录流程绕过报价校验；所有成功均仅代表本地模拟订单。"
)


def selection_service(config):
    request = config.get('configurable', {})
    return TravelSelectionService(request.get('user_id'), request.get('thread_id'),
                                  request.get('travel_searches', {}), request.get('booking_drafts', {}))


async def query_results(product_type, query, config):
    return await asyncio.to_thread(query_results_sync, product_type, query, config)


def query_results_sync(product_type, query, config):
    service = selection_service(config)
    result = search_travel(product_type, query, service.user_id, service.session_id)
    service.searches[result['search_id']] = result
    # 模型看到原文及候选编号，浏览器只接收不含服务端身份的公开结构。
    content = json.dumps(public_result(result), ensure_ascii=False)
    return content, {'travel_searches': service.searches, 'result_sets': [public_result(result)]}


@tool(response_format='content_and_artifact')
async def search_hotel_rooms(search_id: str, candidate_id: str, checkin_date: Optional[str] = None,
                             checkout_date: Optional[str] = None, *, config: RunnableConfig):
    """根据候选编号调用 Rolling MCP 查询所选酒店的房型套餐；沿用酒店标识和已知日期，不重复询问已明确的日期。"""
    service = selection_service(config)
    result, candidate = service.candidate(search_id, candidate_id)
    if candidate['product_type'] != 'hotel':
        raise ValueError('只能为酒店候选项查看房型。')
    query = {**result['query'], 'hotel_name': candidate['details']['hotel_name']}
    if candidate.get('source') == 'rolling':
        query['rolling_hotel_id'] = candidate['details']['rolling_hotel_id']
    if checkin_date:
        query['checkin_date'] = checkin_date
    if checkout_date:
        query['checkout_date'] = checkout_date
    return await query_results('hotel', query, config)


@tool(response_format='content_and_artifact')
async def prepare_travel_booking(search_id: Optional[str] = None, candidate_id: Optional[str] = None,
                                 draft_id: Optional[str] = None, revision: Optional[int] = None,
                                 details: Optional[dict] = None, *, config: RunnableConfig):
    """选择交通或酒店房型候选项并补充预订草稿。details 可含 passengers 姓名数组，高铁火车必填与姓名一一对应的 passenger_phones 电话数组；或酒店日期、room_count、adult_count、child_count、guest_names。不得传价格。返回 ready 后须先取得用户确认再提交预订审批。"""
    service = selection_service(config)
    if draft_id:
        draft = await asyncio.to_thread(service.update, draft_id, revision, details or {})
    elif search_id and candidate_id:
        draft = await asyncio.to_thread(service.select, search_id, candidate_id)
        if details:
            draft = await asyncio.to_thread(service.update, draft['draft_id'], draft['revision'], details)
    else:
        raise ValueError('请提供搜索候选编号或已有草稿编号。')
    return json.dumps(public_draft(draft), ensure_ascii=False), {
        'travel_searches': service.searches, 'booking_drafts': service.drafts,
        'drafts': [public_draft(draft)]}


def approved_snapshot(config, draft_id=None, draft_revision=None):
    request = config.get('configurable', {})
    snapshot = request.get('approved_booking_snapshots', {}).get(request.get('order_tool_call_id'))
    if draft_id and (not snapshot or snapshot.get('draft_id') != draft_id
                     or snapshot.get('draft_revision') != draft_revision):
        raise ValueError('此草稿尚未获批或内容已变化，请重新提交审批。')
    return snapshot
