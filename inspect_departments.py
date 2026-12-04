with open('index.html', 'r', encoding='utf-8') as f:
    content = f.read()

import re

# Find view-departments block
m = re.search(r'(<div[^>]*id="view-departments"[^>]*>.*?)(<div[^>]*id="view-|<footer|</body>)', content, re.DOTALL)
if m:
    print("=== view-departments snippet (first 1000 chars) ===")
    print(m.group(1)[:1000])
    print("=== length ===", len(m.group(1)))
else:
    print("view-departments not found")

# Find how navigateTo or hashchange works
m2 = re.search(r'function navigateTo\([^)]*\)\s*\{[^}]*\}', content)
if m2:
    print("\n=== navigateTo function ===")
    print(m2.group(0))

# Find department filtering / rendering logic
m3 = re.findall(r'function [a-zA-Z0-9_]*(?:Dept|Department|renderTable|filterRegistrations)[a-zA-Z0-9_]*\([^)]*\)\s*\{', content)
print("\n=== Department/Table JS functions ===", m3)
