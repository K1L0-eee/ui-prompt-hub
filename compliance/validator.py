"""Style and prompt compliance validation."""
import json
import re
import sys
from pathlib import Path

POLICY_PATH = Path(__file__).resolve().with_name("guardrails.json")


def load_guardrails():
    with POLICY_PATH.open(encoding="utf-8") as stream:
        return json.load(stream)


def validate_text(text, guardrails=None):
    """Return violations, or an empty list on success."""
    policy = guardrails if guardrails is not None else load_guardrails()
    if not isinstance(text, str):
        return ["text must be a string"]
    return [f"banned term: {term}" for term in policy["banned_brand_terms"]
            if isinstance(term, str) and term and term.casefold() in text.casefold()]


def validate_style(style, guardrails=None):
    policy = guardrails if guardrails is not None else load_guardrails()
    if not isinstance(style, dict):
        return ["style must be an object"]
    errors = [f"missing required field: {key}" for key in policy["required_style_fields"]
              if key not in style or style[key] is None or style[key] == ""]
    palette = style.get("palette")
    if not isinstance(palette, dict):
        errors.append("palette must be an object with six HEX colors")
    else:
        for key in policy["required_palette_keys"]:
            value = palette.get(key)
            if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
                errors.append(f"invalid palette color: {key}")
    errors.extend(validate_text(json.dumps(style, ensure_ascii=False), policy))
    return errors


def validate_styles_file(path):
    try:
        with Path(path).open(encoding="utf-8") as stream:
            data = json.load(stream)
        if not isinstance(data, dict) or not isinstance(data.get("styles"), list):
            raise ValueError("expected an object containing a styles array")
        errors = []
        for index, style in enumerate(data["styles"]):
            errors.extend(f"styles[{index}]: {error}" for error in validate_style(style))
        if errors:
            print("\n".join(errors))
            return 1
        print("Styles are valid.")
        return 0
    except (OSError, ValueError) as exc:
        print(f"Invalid styles file: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: python compliance/validator.py data/styles.json", file=sys.stderr)
        sys.exit(1)
    sys.exit(validate_styles_file(sys.argv[1]))
