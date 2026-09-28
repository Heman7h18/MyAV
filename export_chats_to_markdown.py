#!/usr/bin/env python3
"""
Antigravity Chat & Brain Transcript Exporter
Converts all Antigravity agent conversations into clean, human-readable Markdown files
so that other AI models (Claude, ChatGPT, GPT-4, Llama 3, DeepSeek, etc.) can read and study them.
"""

import os
import glob
import json
import re
from datetime import datetime

def clean_user_content(text):
    if not text:
        return ""
    # Extract content inside <USER_REQUEST> if present
    match = re.search(r'<USER_REQUEST>(.*?)</USER_REQUEST>', text, re.DOTALL)
    if match:
        req = match.group(1).strip()
        if req:
            return req
    # Remove system tags
    text = re.sub(r'<ADDITIONAL_METADATA>.*?</ADDITIONAL_METADATA>', '', text, flags=re.DOTALL)
    text = re.sub(r'<USER_SETTINGS_CHANGE>.*?</USER_SETTINGS_CHANGE>', '', text, flags=re.DOTALL)
    return text.strip()

def export_transcripts(backup_brain_dir, output_dir):
    os.makedirs(output_dir, exist_ok=True)
    conv_dirs = sorted([d for d in glob.glob(f"{backup_brain_dir}/*") if os.path.isdir(d)])
    
    print(f"[*] Processing {len(conv_dirs)} conversation brain directories...")
    
    master_index = []
    all_conversations = []
    
    for idx, d in enumerate(conv_dirs, 1):
        cid = os.path.basename(d)
        log_file = os.path.join(d, ".system_generated", "logs", "overview.txt")
        if not os.path.exists(log_file):
            # Check alternative transcript paths
            log_file = os.path.join(d, ".system_generated", "logs", "transcript.jsonl")
            if not os.path.exists(log_file):
                continue
                
        messages = []
        start_time = None
        
        with open(log_file, "r", encoding="utf-8", errors="replace") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    step = json.loads(line)
                    step_type = step.get("type")
                    source = step.get("source")
                    content = step.get("content", "")
                    created_at = step.get("created_at", "")
                    
                    if not start_time and created_at:
                        start_time = created_at
                        
                    if step_type == "USER_INPUT" and content:
                        clean_msg = clean_user_content(content)
                        if clean_msg:
                            messages.append({
                                "role": "User",
                                "time": created_at,
                                "content": clean_msg
                            })
                    elif step_type == "PLANNER_RESPONSE" and content:
                        messages.append({
                            "role": "Antigravity Assistant",
                            "time": created_at,
                            "content": content.strip()
                        })
                except Exception:
                    continue
                    
        if not messages:
            continue
            
        conv_title = f"Conversation {idx} (ID: {cid})"
        date_str = start_time[:10] if start_time else "Unknown Date"
        
        # Build individual MD
        indiv_md = [
            f"# {conv_title}",
            f"**Session Date**: {start_time or 'Unknown'}",
            f"**Conversation UUID**: `{cid}`",
            f"**Total Dialog Turns**: {len(messages)}",
            "\n---\n"
        ]
        
        for msg in messages:
            role_emoji = "👤" if msg["role"] == "User" else "🤖"
            indiv_md.append(f"### {role_emoji} {msg['role']} ({msg['time']})\n")
            indiv_md.append(f"{msg['content']}\n")
            indiv_md.append("---\n")
            
        indiv_file = os.path.join(output_dir, f"{idx:02d}_conversation_{date_str}_{cid[:8]}.md")
        with open(indiv_file, "w", encoding="utf-8") as out_f:
            out_f.write("\n".join(indiv_md))
            
        master_index.append(f"- [{conv_title} — {date_str} ({len(messages)} messages)](./{os.path.basename(indiv_file)})")
        all_conversations.extend(indiv_md)
        all_conversations.append("\n\n" + "="*80 + "\n\n")

    # Write Master Compilation & Index
    index_file = os.path.join(output_dir, "README.md")
    with open(index_file, "w", encoding="utf-8") as f:
        f.write("# Exported Antigravity Chat Transcripts\n\n")
        f.write("This directory contains human-readable, decrypted Markdown transcripts of all past Antigravity pair-programming sessions.\n\n")
        f.write("## Conversation Index\n\n")
        f.write("\n".join(master_index))
        f.write("\n")
        
    master_file = os.path.join(output_dir, "ALL_CONVERSATIONS_COMBINED.md")
    with open(master_file, "w", encoding="utf-8") as f:
        f.write("# Comprehensive Antigravity Chat History Export\n\n")
        f.write("\n".join(all_conversations))
        
    print(f"[✓] Successfully exported {len(master_index)} conversation sessions into: {output_dir}")
    print(f"    - Index file      : {index_file}")
    print(f"    - Combined export : {master_file}")

if __name__ == "__main__":
    backup_brain = "/home/avgarde/MyAV/antigravity_backup_2026-09-01/gemini_antigravity/brain"
    output_path = "/home/avgarde/MyAV/exported_chat_transcripts"
    export_transcripts(backup_brain, output_path)
