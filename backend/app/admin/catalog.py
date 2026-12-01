from importlib import import_module

from langchain_core.tools import BaseTool

from backend.app.admin.storage import save_resource
from backend.app.core.settings import get_settings


AGENTS = {
    "primary_assistant": ("primary_assistant", "主助手", "primary", "primary_assistant_prompt", "primary_assistant_tools"),
    "update_flight": ("flight_booking_assistant", "航班助手", "business", "flight_booking_prompt", "update_flight_tools"),
    "book_hotel": ("hotel_booking_assistant", "酒店助手", "business", "hotel_booking_prompt", "book_hotel_tools"),
    "book_car_rental": ("car_rental_assistant", "租车助手", "business", "car_rental_prompt", "book_car_rental_tools"),
    "book_excursion": ("excursion_assistant", "行程助手", "business", "excursion_prompt", "book_excursion_tools"),
}
WRITE_TOOLS = {"book_flight", "update_ticket_to_new_flight", "cancel_ticket", "book_hotel", "update_hotel",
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
                      "model_id": "model-default", "enabled": True, "tool_ids": tool_ids, "knowledge_base_ids": []},
                      resource_id="agent-" + agent_id, seed=True)
    for name, item in tools.items():
        save_resource("tools", {"name": name, "description": item.description,
                      "source": "builtin", "input_schema": tool_schema(item),
                      "agent_ids": bindings[name], "enabled": True, "approval_policy": "always" if name in WRITE_TOOLS else "never"},
                      resource_id=name, seed=True)
    save_resource("settings", {"kind": "model", "name": "默认模型服务", "base_url": settings.OPENAI_BASE_URL or "https://api.openai.com/v1",
                  "model": settings.OPENAI_MODEL, "api_key": settings.OPENAI_API_KEY, "enabled": True},
                  resource_id="model-default", seed=True)
    save_resource("settings", {"kind": "feishu", "name": "飞书审批", "app_id": settings.FEISHU_APP_ID,
                  "approval_code": settings.FEISHU_APPROVAL_CODE, "applicant_user_id": settings.FEISHU_APPLICANT_USER_ID,
                  "form_field_id": settings.FEISHU_FORM_FIELD_ID, "app_secret": settings.FEISHU_APP_SECRET,
                  "enabled": settings.FEISHU_ENABLED}, resource_id="feishu", seed=True)
