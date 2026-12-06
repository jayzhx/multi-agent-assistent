from importlib import import_module

from langchain_core.tools import BaseTool

from backend.app.admin.storage import save_resource
from backend.app.core.settings import get_settings
from backend.app.db.database import get_connection
from backend.app.core.agent_policy import PRIMARY_READ_TOOLS, agent_tool_allowed
from psycopg.types.json import Jsonb


AGENTS = {
    "primary_assistant": ("primary_assistant", "主助手", "primary", "primary_assistant_prompt", "primary_assistant_tools"),
    "update_flight": ("flight_booking_assistant", "交通助手", "business", "flight_booking_prompt", "update_flight_tools"),
    "book_hotel": ("hotel_booking_assistant", "酒店助手", "business", "hotel_booking_prompt", "book_hotel_tools"),
    "book_car_rental": ("car_rental_assistant", "租车助手", "business", "car_rental_prompt", "book_car_rental_tools"),
    "book_excursion": ("excursion_assistant", "行程助手", "business", "excursion_prompt", "book_excursion_tools"),
}
WRITE_TOOLS = {"book_train", "update_train", "cancel_train", "book_flight", "update_ticket_to_new_flight", "cancel_ticket", "book_hotel", "update_hotel",
               "cancel_hotel", "book_car_rental", "update_car_rental", "cancel_car_rental", "book_excursion",
               "update_excursion", "cancel_excursion", "retry_order_booking"}


def builtin_tools():
    module = import_module("backend.app.agents.tools")
    return {name: getattr(module, name) for name in module.__all__ if isinstance(getattr(module, name), BaseTool)}


def tool_schema(item):
    schema = item.get_input_schema()
    return schema.model_json_schema() if hasattr(schema, "model_json_schema") else schema.schema()


def agent_components(agent_id):
    agent_id = agent_id.removeprefix("agent-")
    module_name, _, _, prompt_name, tools_name = AGENTS[agent_id]
    module = import_module(f"backend.app.agents.assistants.{module_name}")
    return getattr(module, prompt_name), getattr(module, tools_name)


def seed_catalog():
    settings = get_settings()
    tools = builtin_tools()
    bindings = {name: [] for name in tools}
    for agent_id, (_, name, category, _, _) in AGENTS.items():
        prompt, agent_tools = agent_components(agent_id)
        tool_ids = [item.name for item in agent_tools if isinstance(item, BaseTool) and item.name in tools]
        for tool_id in tool_ids:
            bindings[tool_id].append("agent-" + agent_id)
        save_resource("agents", {"name": name, "category": category, "prompt": prompt.messages[0].prompt.template,
                      "model_id": "model-default", "enabled": True, "tool_ids": tool_ids, "knowledge_base_ids": [],
                      "knowledge_tool_version": 1},
                      resource_id="agent-" + agent_id, seed=True)
        # 只升级一次旧配置，之后尊重管理员主动解绑或停用的选择。
        with get_connection() as conn:
            conn.execute("""UPDATE config_resources SET data = data || jsonb_build_object(
                'tool_ids', CASE WHEN data->'tool_ids' ? 'search_knowledge' THEN data->'tool_ids'
                                ELSE COALESCE(data->'tool_ids','[]'::jsonb) || '["search_knowledge"]'::jsonb END,
                'knowledge_tool_version', 1)
                WHERE resource_type='agents' AND id=%s AND id!='agent-primary_assistant'
                  AND NOT (data ? 'knowledge_tool_version')""",
                ("agent-" + agent_id,))
    for name, item in tools.items():
        save_resource("tools", {"name": name, "description": item.description,
                      "source": "builtin", "input_schema": tool_schema(item),
                      "agent_ids": bindings[name], "enabled": True, "approval_policy": "always" if name in WRITE_TOOLS else "never"},
                      resource_id=name, seed=True)
    # 一次性清理主助手的旧航班查询绑定，只替换旧提示词中的对应规则。
    with get_connection() as conn:
        upgraded = conn.execute("""UPDATE config_resources SET data = data || jsonb_build_object(
            'tool_ids', COALESCE(data->'tool_ids', '[]'::jsonb) - 'search_flights',
            'prompt', replace(replace(replace(data->>'prompt', %s, %s), %s, %s), %s, %s),
            'flight_delegation_version', 1), updated_time=CURRENT_TIMESTAMP
            WHERE resource_type='agents' AND id='agent-primary_assistant'
              AND NOT (data ? 'flight_delegation_version') RETURNING id""", (
                "你的主要职责是查询国内航班信息、航司政策以及相关出行服务信息，以回答客户的问题。",
                "你的主要职责是理解客户需求、查询航司政策和订单信息，并将航班查询等具体业务委派给对应助手。",
                "- 航班预订/改签/取消 → ToFlightBookingAssistant",
                "- 航班查询/预订/改签/取消 → ToFlightBookingAssistant",
                "1. 使用 search_flights 检查当前预订",
                "1. 若用户查询已有订单，使用 fetch_user_orders 检查当前订单",
            )).fetchone()
        if upgraded:
            conn.execute("""UPDATE config_resources SET data=jsonb_set(data, '{agent_ids}',
                COALESCE(data->'agent_ids', '[]'::jsonb) - 'agent-primary_assistant'),
                updated_time=CURRENT_TIMESTAMP WHERE resource_type='tools' AND id='search_flights'
                AND data->'agent_ids' ? 'agent-primary_assistant'""")
    upgrade_agent_architecture()
    upgrade_meituan_travel(tools)
    upgrade_local_hotel_quotes()
    upgrade_rolling_hotels(tools)
    save_resource("settings", {"kind": "model", "name": "默认模型服务", "base_url": settings.OPENAI_BASE_URL or "https://api.openai.com/v1",
                  "model": settings.OPENAI_MODEL, "api_key": settings.OPENAI_API_KEY, "enabled": True},
                  resource_id="model-default", seed=True)
    save_resource("settings", {"kind": "feishu", "name": "飞书审批", "app_id": settings.FEISHU_APP_ID,
                  "approval_code": settings.FEISHU_APPROVAL_CODE, "applicant_user_id": settings.FEISHU_APPLICANT_USER_ID,
                  "form_field_id": settings.FEISHU_FORM_FIELD_ID, "app_secret": settings.FEISHU_APP_SECRET,
                  "enabled": settings.FEISHU_ENABLED}, resource_id="feishu", seed=True)


def upgrade_meituan_travel(tools):
    """一次性补充新能力，不覆盖管理员模型、启停、自定义提示词及已有解绑。"""
    additions = {'update_flight': ['search_trains', 'book_train', 'update_train', 'cancel_train', 'prepare_travel_booking'],
                 'book_hotel': ['search_hotel_rooms', 'prepare_travel_booking']}
    with get_connection() as conn:
        for agent_id, names in additions.items():
            resource_id = 'agent-' + agent_id
            row = conn.execute("SELECT data FROM config_resources WHERE resource_type='agents' AND id=%s FOR UPDATE", (resource_id,)).fetchone()
            if not row or row[0].get('meituan_travel_version') == 1:
                continue
            data = dict(row[0])
            data['tool_ids'] = list(dict.fromkeys(data.get('tool_ids', []) + names))
            data['meituan_travel_version'] = 1
            if agent_id == 'update_flight' and data.get('name') == '航班助手':
                data['name'] = '交通助手'
            conn.execute('UPDATE config_resources SET data=%s,updated_time=CURRENT_TIMESTAMP WHERE id=%s', (Jsonb(data), resource_id))
            for name in names:
                conn.execute("""UPDATE config_resources SET data=jsonb_set(data,'{agent_ids}',
                    (COALESCE(data->'agent_ids','[]'::jsonb)-%s)||%s::jsonb) WHERE resource_type='tools' AND id=%s""",
                    (resource_id, Jsonb([resource_id]), name))
        for name in ('search_flights', 'search_hotels', 'book_flight', 'book_hotel', 'update_ticket_to_new_flight', 'update_hotel'):
            conn.execute("""UPDATE config_resources SET data=data||%s WHERE resource_type='tools' AND id=%s
                AND NOT(data ? 'meituan_travel_version')""", (Jsonb({'input_schema': tool_schema(tools[name]), 'meituan_travel_version': 1}), name))


def upgrade_local_hotel_quotes():
    """一次性接回本地报价能力，保留管理员提示词、模型和后续解绑。"""
    with get_connection() as conn:
        row = conn.execute("""SELECT data FROM config_resources WHERE resource_type='agents'
            AND id='agent-book_hotel' FOR UPDATE""").fetchone()
        if not row or row[0].get('local_hotel_quotes_version') == 1:
            return
        data = dict(row[0])
        data['tool_ids'] = list(dict.fromkeys(data.get('tool_ids', []) + ['search_local_hotels']))
        data['local_hotel_quotes_version'] = 1
        conn.execute("""UPDATE config_resources SET data=%s,updated_time=CURRENT_TIMESTAMP
            WHERE resource_type='agents' AND id='agent-book_hotel'""", (Jsonb(data),))
        conn.execute("""UPDATE config_resources SET data=jsonb_set(data,'{agent_ids}',
            (COALESCE(data->'agent_ids','[]'::jsonb)-'agent-book_hotel')||'["agent-book_hotel"]'::jsonb)
            WHERE resource_type='tools' AND id='search_local_hotels'""")


def upgrade_rolling_hotels(tools):
    """一次性更新酒店查询工具元数据，保留管理员启停、绑定和自定义说明。"""
    with get_connection() as conn:
        for name in ('search_hotels', 'search_hotel_rooms'):
            row = conn.execute("SELECT data FROM config_resources WHERE resource_type='tools' AND id=%s FOR UPDATE",
                               (name,)).fetchone()
            if not row or row[0].get('rolling_hotel_version') == 1:
                continue
            data = dict(row[0])
            description = data.get('description', '')
            if (description.startswith('通过美团查询真实酒店') or
                    description.startswith('根据搜索候选编号查看指定酒店')):
                data['description'] = tools[name].description
            data.update(input_schema=tool_schema(tools[name]), rolling_hotel_version=1)
            conn.execute("UPDATE config_resources SET data=%s,updated_time=CURRENT_TIMESTAMP WHERE resource_type='tools' AND id=%s",
                         (Jsonb(data), name))


def upgrade_agent_architecture():
    from backend.app.agents.assistants.primary_assistant import normalize_primary_prompt
    with get_connection(rows_as_dict=True) as conn:
        for agent_id, additions in (("primary_assistant", ("search_faq", "fetch_pending_action")),
                                    ("update_flight", ("fetch_user_flight_information",)), ("book_excursion", ())):
            resource_id = "agent-" + agent_id
            marker = "primary_architecture_version" if agent_id == "primary_assistant" else "business_architecture_version"
            row = conn.execute("""SELECT data FROM config_resources WHERE resource_type='agents'
                AND id=%s FOR UPDATE""", (resource_id,)).fetchone()
            if not row or row["data"].get(marker) == 1:
                continue
            data = row["data"]
            tool_ids = [name for name in data.get("tool_ids", []) if agent_tool_allowed(agent_id, name)]
            for name in additions:
                if name not in tool_ids:
                    tool_ids.append(name)
            data.update(tool_ids=tool_ids, **{marker: 1})
            if agent_id == "primary_assistant":
                data["prompt"] = normalize_primary_prompt(data.get("prompt", ""))
                conn.execute("""UPDATE config_resources SET data=jsonb_set(data, '{approval_policy}', '"never"'::jsonb)
                    WHERE resource_type='tools' AND id=ANY(%s)""", (list(PRIMARY_READ_TOOLS),))
            conn.execute("UPDATE config_resources SET data=%s,updated_time=CURRENT_TIMESTAMP WHERE id=%s",
                         (Jsonb(data), resource_id))
            # 在同一事务内同步双向工具绑定，后续启动不覆盖管理员主动解绑。
            conn.execute("""UPDATE config_resources SET data=jsonb_set(data, '{agent_ids}',
                CASE WHEN id=ANY(%s) THEN (COALESCE(data->'agent_ids','[]'::jsonb)-%s) || %s::jsonb
                     ELSE COALESCE(data->'agent_ids','[]'::jsonb)-%s END)
                WHERE resource_type='tools' AND (id=ANY(%s) OR data->'agent_ids' ? %s)""",
                (tool_ids, resource_id, Jsonb([resource_id]), resource_id, tool_ids, resource_id))
