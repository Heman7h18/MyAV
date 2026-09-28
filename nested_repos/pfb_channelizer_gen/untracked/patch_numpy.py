import os
import re

root_dir = "/home/avgarde/MyAV/pfb_channelizer_gen/phy_tools"

for dirpath, _, filenames in os.walk(root_dir):
    for filename in filenames:
        if filename.endswith(".py"):
            filepath = os.path.join(dirpath, filename)
            with open(filepath, 'r', encoding='utf-8') as f:
                content = f.read()
            
            # Replace exact matches of np.float and np.int
            new_content = re.sub(r'\bnp\.float\b', 'float', content)
            new_content = re.sub(r'\bnp\.int\b', 'int', new_content)
            
            if new_content != content:
                with open(filepath, 'w', encoding='utf-8') as f:
                    f.write(new_content)
                print(f"Patched: {filepath}")
