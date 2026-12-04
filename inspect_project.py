import re

with open('index.html', 'r', encoding='utf-8') as f:
    content = f.read()

sections = re.findall(r'id=["\']([^"\']+)["\']', content)
target_ids = [s for s in sections if any(k in s.lower() for k in ['dept', 'view', 'section', 'regist', 'scout', 'friend', 'tab'])]
print("Matching IDs in index.html:")
for tid in target_ids:
    print(" -", tid)

# Check navigation links
nav_links = re.findall(r'href=["\'](#[^"\']+)["\']', content)
print("\nNav hash links:")
for nl in set(nav_links):
    print(" -", nl)

# Check route switching JS logic
hash_matches = re.findall(r'location\.hash|hashchange|showSection|switchTab|navigateTo', content)
print("\nHash routing matches:", set(hash_matches))
