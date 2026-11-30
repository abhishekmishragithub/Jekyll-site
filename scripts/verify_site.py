"""Verify generated pages, local links, metadata, and publishing boundaries."""
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit, unquote
import json
import sys
import xml.etree.ElementTree as ET

root = Path(sys.argv[1] if len(sys.argv) > 1 else '_site').resolve()
base = sys.argv[2].rstrip('/') if len(sys.argv) > 2 else ''
errors = []

class Page(HTMLParser):
    def __init__(self, path):
        super().__init__()
        self.path, self.links, self.ids, self.headings, self.canonicals = path, [], set(), 0, []
        self.title, self.in_title, self.lang = '', False, False
        self.metadata = {}
        self.feed(path.read_text())
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'):
            if a['id'] in self.ids: errors.append(f'{self.path}: duplicate id {a["id"]}')
            self.ids.add(a['id'])
        if tag == 'html': self.lang = bool(a.get('lang'))
        if tag == 'title': self.in_title = True
        if tag == 'h1': self.headings += 1
        if tag == 'meta':
            key = a.get('property') or a.get('name')
            if key and a.get('content'):
                self.metadata.setdefault(key, []).append(a['content'])
        if tag == 'link' and a.get('rel') == 'canonical': self.canonicals.append(a.get('href', ''))
        if tag in ('a', 'link') and a.get('href'): self.links.append(a['href'])
        if tag in ('img', 'script') and a.get('src'): self.links.append(a['src'])
        if tag == 'img' and 'alt' not in a: errors.append(f'{self.path}: image has no alt text')

    def handle_data(self, data):
        if self.in_title: self.title += data

    def handle_endtag(self, tag):
        if tag == 'title': self.in_title = False

pages = {p.resolve(): Page(p) for p in root.rglob('*.html')}
for path, page in pages.items():
    if not (page.lang and page.title and page.metadata.get('description')): errors.append(f'{path}: missing metadata')
    if page.headings != 1: errors.append(f'{path}: expected one h1, got {page.headings}')
    if len(page.canonicals) != 1 or not page.canonicals[0].startswith('https://abhishekmishra.dev/'):
        errors.append(f'{path}: invalid canonical URL')
    for link in page.links:
        u = urlsplit(link)
        if u.scheme or u.netloc: continue
        raw = unquote(u.path)
        if base and raw.startswith(base + '/'): raw = raw[len(base):]
        target = (root / raw.lstrip('/')) if raw.startswith('/') else (path.parent / raw if raw else path)
        if target.is_dir(): target /= 'index.html'
        target = target.resolve()
        if not target.exists(): errors.append(f'{path.relative_to(root)}: missing {link}')
        elif u.fragment and target in pages and unquote(u.fragment) not in pages[target].ids:
            errors.append(f'{path.relative_to(root)}: missing fragment {link}')

share_image = '/assets/portfolio/coffee-share-devex.jpg'
share_url = f'https://abhishekmishra.dev{base}{share_image}'
for route in ('index.html', 'coffee/index.html'):
    page = pages.get(root / route)
    if page:
        tags = {'og:image': share_url, 'twitter:image': share_url, 'og:image:width': '1200',
                'og:image:height': '630', 'twitter:card': 'summary_large_image'}
        for key, value in tags.items():
            if page.metadata.get(key) != [value]:
                errors.append(f'{route}: expected {key} to be {value}')
home = pages.get(root / 'index.html')
if home:
    if not 50 <= len(home.title.strip()) <= 60:
        errors.append('Homepage title should be 50–60 characters')
    descriptions = home.metadata.get('description', [])
    social_descriptions = home.metadata.get('og:description', [])
    if any('bengaluru' in text.lower() for text in [home.title, *descriptions, *social_descriptions]):
        errors.append('Homepage metadata should omit location')
    if len(descriptions) != 1 or not 150 <= len(descriptions[0]) <= 160:
        errors.append('Homepage search description should be 150–160 characters')
    if (len(social_descriptions) != 1 or len(social_descriptions[0]) > 125
            or home.metadata.get('twitter:description') != social_descriptions):
        errors.append('Homepage social descriptions should match and fit within 125 characters')
if not (root / share_image.lstrip('/')).is_file():
    errors.append(f'Missing share image: {share_image}')

expected = ['index.html', 'about/index.html', 'archive/index.html', 'resume/index.html',
            'coffee/index.html', '404.html',
            'how-to-buy-health-insurance/index.html',
            'deploying-fastapi-python-application-with-yugabyteDB-to-heroku/index.html',
            'moving-a-python-application-to-a-distributed-database-in-three-easy-steps/index.html',
            'Abhishek_Mishra_resume_v2.pdf', 'keybase.txt']
for name in expected:
    if not (root / name).is_file(): errors.append(f'Missing preserved route: {name}')
for name in ['docs', 'scripts', 'tests', 'vendor', '.git', '.bundle', '.openai', 'Gemfile.lock', 'Gemfile', 'netlify.toml']:
    if (root / name).exists(): errors.append(f'Build leaks development file: {name}')
for name in ['feed.xml', 'sitemap.xml']:
    tree = ET.parse(root / name)
    for element in tree.iter():
        if element.text and 'https:/dev.to/' in element.text and 'https://dev.to/' not in element.text:
            errors.append(f'{name}: malformed external URL')
if not (root / 'Abhishek_Mishra_resume_v2.pdf').read_bytes().startswith(b'%PDF'):
    errors.append('Legacy résumé URL is not a PDF')
if 'BEGIN PGP MESSAGE' not in (root / 'keybase.txt').read_text(): errors.append('Keybase proof missing')
work = json.loads(Path('_data/work.json').read_text())
archive = (root / 'archive/index.html').read_text()
for item in work:
    if item['url'] not in archive: errors.append(f'Index lost {item["id"]}')
# Contact details must stay obfuscated in rendered pages and feeds.
for path in list(root.rglob('*.html')) + list(root.rglob('*.xml')):
    rendered = path.read_text()
    if 'geekabhi@outlook.com' in rendered or 'abhishekmishra@duck.com' in rendered:
        errors.append(f'{path.relative_to(root)}: obsolete or unobfuscated email contact')
for name in ['index.html', 'about/index.html']:
    rendered = (root / name).read_text()
    if 'abhishekmishra[at]duck[dot]com' not in rendered:
        errors.append(f'{name}: missing obfuscated contact address')
    if 'https://www.linkedin.com/in/stalwartcoder/' not in rendered:
        errors.append(f'{name}: missing LinkedIn contact')
# Photo data is a rendering contract, including on baseurl deployments.
photos = json.loads(Path('_data/photos.json').read_text())
about = (root / 'about/index.html').read_text()
for photo in photos:
    for key in ['src', 'full']:
        expected_url = base + photo[key]
        if about.count('"' + expected_url + '"') != 1:
            errors.append(f'About must render {photo["id"]} {key} exactly once at {expected_url}')
# Native disclosure must partition, rather than duplicate, the expanded photos.
class Album(HTMLParser):
    def __init__(self):
        super().__init__()
        self.inside, self.count, self.expanded_urls, self.lazy = False, 0, set(), True
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'details' and 'photo-album' in a.get('class', '').split():
            self.inside = True
            self.count += 1
            if 'open' in a: errors.append('Expanded photo albums should begin collapsed')
        if self.inside and tag == 'img':
            self.expanded_urls.add(a.get('src'))
            self.lazy = self.lazy and a.get('loading') == 'lazy'
    def handle_endtag(self, tag):
        if tag == 'details': self.inside = False
album = Album()
album.feed(about)
expected_expanded = {base + p['src'] for p in photos if p.get('more')}
if album.count != 2 or album.expanded_urls != expected_expanded or not album.lazy:
    errors.append('Expanded albums must contain exactly the lazy-loaded extra photos in two disclosures')
if 'brew-server.webp' not in (root / 'index.html').read_text():
    errors.append('Homepage is missing the approved server-and-pour illustration')
for name in ['assets/portfolio/brew-sequence.png', 'assets/portfolio/brew-sequence.webp',
             'smooth.html', 'review.html', 'variants.html', 'corner.mjs', 'puppet-v1.png']:
    if (root / name).exists(): errors.append(f'Build includes superseded or local-only art: {name}')
if errors:
    print('\n'.join(errors))
    sys.exit(1)
print(f'PASS: {len(pages)} HTML pages, {len(work)} index entries, local links/anchors, metadata, feed, sitemap, legacy routes, and publishing exclusions')
