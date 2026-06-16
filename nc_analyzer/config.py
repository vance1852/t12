import os
import yaml

_DEFAULT_CONFIG_PATH = os.path.join(os.path.dirname(__file__), "config.yaml")


def load_config(path=None):
    p = path or _DEFAULT_CONFIG_PATH
    with open(p, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def get_axis_config(cfg, axis):
    return cfg["machine"]["axes"][axis.lower()]


def get_spindle_config(cfg):
    return cfg["machine"]["spindle"]


def get_safe_retract_z(cfg):
    return cfg["machine"]["safe_retract_z"]


def get_tool_wear_params(cfg, tool_no):
    tools = cfg.get("tool_wear", {}).get("tools", {})
    key = str(tool_no)
    if key in tools:
        params = dict(cfg["tool_wear"]["default"])
        params.update(tools[key])
        return params
    return dict(cfg["tool_wear"]["default"])


def get_output_params(cfg):
    return cfg.get("output", {})
