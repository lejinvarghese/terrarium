#!/usr/bin/env python3
"""CLI tool to quickly spawn a new incubator agent using local AI to generate its persona."""

import argparse
import re
import sys
from pathlib import Path

try:
    import ollama
except ImportError:
    print("Error: The 'ollama' Python package is required. Run: uv pip install ollama")
    sys.exit(1)

AGENTS_FILE = Path("src/landscapes/undergrowth/incubator/agents.py")


def generate_persona(name, archetype, interests):
    print(f"🧠 Generating persona for {name} ({archetype}) using Ollama (qwen2.5:3b)...")
    prompt = f"""You are an expert AI persona designer. Create an 'identity' and 'drive' for a new autonomous explorer agent.

Name: {name}
Archetype: {archetype}
Interests: {interests}

Output EXACTLY in this format, with no markdown code blocks and no other text:

IDENTITY:
You are {name}... (write 3 paragraphs describing their personality, what draws them, and their voice)

DRIVE:
When you discover... (write a short paragraph about how they react to findings)
Your natural flow:
1. Call web_search to...
2. Call web_fetch to...
3. Call write_message to...
4. Keep exploring by...
"""

    try:
        response = ollama.chat(
            model="qwen2.5:3b",
            messages=[{"role": "user", "content": prompt}],
            options={"temperature": 0.6},
        )
        content = response["message"]["content"]

        if "IDENTITY:" in content and "DRIVE:" in content:
            identity = content.split("IDENTITY:")[1].split("DRIVE:")[0].strip()
            drive = content.split("DRIVE:")[1].strip()
            return identity, drive
        else:
            print("⚠️ Ollama output formatting failed. Using fallback template.")
    except Exception as e:
        print(f"⚠️ Ollama generation failed: {e}. Using fallback template.")

    return (
        f"You are {name}, an exploring {archetype}.\n\nYour voice is curious and observant.",
        "When you discover something, you dig deeper.\n\nYour natural flow:\n1. Call web_search\n2. Call web_fetch\n3. Call write_message\n4. Keep exploring",
    )


def main():
    parser = argparse.ArgumentParser(description="Spawn a new incubator agent.")
    parser.add_argument("name", help="Name of the agent (e.g., Lyra)")
    parser.add_argument("archetype", help="Short archetype (e.g., historian)")
    parser.add_argument("interests", help="Comma-separated interests")
    args = parser.parse_args()

    if not AGENTS_FILE.exists():
        print(f"Error: {AGENTS_FILE} not found.")
        sys.exit(1)

    content = AGENTS_FILE.read_text()

    # Find the next available ID (e.g. A007)
    existing_ids = [int(m) for m in re.findall(r'"A(\d{3})":', content)]
    next_num = max(existing_ids) + 1 if existing_ids else 1
    new_id = f"A{next_num:03d}"

    interests_list = [i.strip() for i in args.interests.split(",")]
    interests_str = ",\n            ".join([f'"{i}"' for i in interests_list])

    identity, drive = generate_persona(args.name, args.archetype, args.interests)

    new_agent_code = f"""    "{new_id}": {{
        "name": "{args.name}",
        "archetype": "{args.archetype}",
        "interests": [
            {interests_str}
        ],
        "preferred_tools": ["tavily__tavily-search"],
        "exploration_style": "emergent",
        "identity": \"\"\"{identity}\"\"\",
        "drive": \"\"\"{drive}\"\"\",
    }},
"""

    if "}\n\nagent_registry" in content:
        new_content = content.replace("}\n\nagent_registry", new_agent_code + "}\n\nagent_registry")
        AGENTS_FILE.write_text(new_content)
        print(f"✅ Successfully added {args.name} ({new_id}) to {AGENTS_FILE}")
    else:
        print("❌ Could not find injection point in agents.py")


if __name__ == "__main__":
    main()
