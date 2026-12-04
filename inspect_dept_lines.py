with open('index.html', 'r', encoding='utf-8') as f:
    lines = f.readlines()

for i, l in enumerate(lines):
    if 'view-departments' in l:
        print(f"Line {i+1}: {l.strip()}")
        print("\n".join(lines[i:i+80]))
        break
