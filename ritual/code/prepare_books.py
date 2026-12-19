"""Download selected English dream books and build a preliminary corpus."""
import argparse
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
import urllib.parse
import urllib.request

class Links(HTMLParser):
    def __init__(self):super().__init__();self.links=[]
    def handle_starttag(self,tag,attrs):
        if tag=='a':
            a=dict(attrs)
            if 'href' in a:self.links.append(a)

def fetch(url,referer=None):
    headers={'User-Agent':'DreamCorpusStudy/1.0 (personal research download)'}
    if referer:headers['Referer']=referer
    with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=45) as r:
        return r.read(),r.headers.get('Content-Type',''),r.geturl()

def extract_body(text, book=None):
    text=text.replace('\r\n','\n').replace('\r','\n').lstrip('\ufeff')
    start=re.search(r'^\*\*\* START OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*\s*$',text,re.M|re.I)
    end=re.search(r'^\*\*\* END OF (?:THE|THIS) PROJECT GUTENBERG EBOOK[^\n]*\*\*\*\s*$',text,re.M|re.I)
    if not start or not end or end.start()<=start.end():
        raise ValueError('Gutenberg body markers missing; inspect the source before training.')
    body=text[start.end():end.start()].strip()
    book=book or {}
    if book.get('body_start'):
        at=body.find(book['body_start'])
        if at<0:raise ValueError('Verified prose start not found; inspect the source edition.')
        body=body[at:]
    if book.get('body_end'):
        at=body.rfind(book['body_end'])
        if at<0:raise ValueError('Verified prose end not found; inspect the source edition.')
        body=body[:at]
    if book.get('body_end_regex'):
        match=re.search(book['body_end_regex'],body,re.M)
        if not match:raise ValueError('Verified prose end pattern not found; inspect the source edition.')
        body=body[:match.start()]
    if book.get('remove_chapter_footnotes'):
        body=re.sub(r'^FOOTNOTES:\s*\n.*?(?=^CHAPTER [IVXLCDM]+\s*$|\Z)','',body,flags=re.M|re.S)
    if book.get('remove_reference_markers'):
        body=re.sub(r'\[(?:[0-9]+|[A-Z]{1,3})\]|\{[0-9]+[a-z]?\}', '', body)
    # Edition page markers and illustration labels are formatting, not prose.
    body=re.sub(r'\[(?:Pg|Page|p\.)\s*[^\]]+\]', '', body, flags=re.I)
    body=re.sub(r'\[Illustration[^\]]*\]', '', body, flags=re.I)
    body=body.translate(str.maketrans({'‘': chr(39), '’': chr(39), '“': chr(34), '”': chr(34), '—': '--', '–': '-', '\xa0': ' '}))
    # Rejoin wrapped lines while preserving paragraphs. No generated text added.
    paragraphs=[re.sub(r'\s+',' ',p).strip() for p in re.split(r'\n\s*\n',body)]
    return [p for p in paragraphs if p]

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,default=Path(__file__).resolve().parents[1]/'texts/sources.json')
    parser.add_argument('--output',type=Path,default=Path(__file__).resolve().parents[1]/'texts')
    args=parser.parse_args()
    config=json.loads(args.config.read_text(encoding='utf-8'))
    root=args.output.resolve();(root/'originals').mkdir(parents=True,exist_ok=True);(root/'cleaned').mkdir(exist_ok=True)
    (root/'prepared').mkdir(exist_ok=True)
    report=[];seen=set();combined=[];paragraph_records=[];failed=[]
    for book in config['books']:
        if not book.get('enabled',False):continue
        gid=str(book['gutenberg_id']);name=book['filename'];path=root/'originals'/name
        if Path(name).name!=name or not name.endswith('.txt'):raise ValueError('Unsafe filename in sources.json')
        page='https://www.gutenberg.org/ebooks/'+gid
        try:
            if path.exists():
                data=path.read_bytes();url='cached local copy'
            else:
                landing,_,_=fetch(page)
                links=Links();links.feed(landing.decode('utf-8'))
                text_links=[a for a in links.links if 'text/plain' in a.get('type','')]
                text_links.sort(key=lambda a: 'utf-8' not in (a.get('type','')+' '+a.get('href','')).lower())
                candidates=[a['href'] for a in text_links]
                if not candidates:
                    candidates=[a['href'] for a in links.links if '.txt' in a['href'] and 'send/' not in a['href']]
                if not candidates:raise ValueError('No TXT link found. Use the book landing page to download Plain Text manually.')
                data,content_type,url=fetch(urllib.parse.urljoin(page,candidates[0]),page)
                if 'html' in content_type.lower():raise ValueError('Received a webpage instead of TXT')
            text=data.decode('utf-8-sig')
            # Check title words before accepting a cached or downloaded file.
            if not all(word.lower() in text[:25000].lower() for word in book['verify_title_words']):
                raise ValueError('Downloaded text does not match the expected title')
            paragraphs=extract_body(text,book)
            if sum(map(len,paragraphs))<5000:raise ValueError('Unexpectedly short book')
            if not path.exists():path.write_bytes(data)
            kept=[];duplicates=0
            for p in paragraphs:
                normalized=re.sub(r'\s+',' ',p).casefold().strip()
                digest=hashlib.sha256(normalized.encode()).hexdigest()
                if len(normalized)>=100 and digest in seen:duplicates+=1;continue
                if len(normalized)>=100:seen.add(digest)
                kept.append(p);combined.append(p)
                paragraph_records.append(dict(source_id=gid,title=book['title'],author=book['author'],source_url=page,text=p))
            body='\n\n'.join(kept)+'\n'
            (root/'cleaned'/name).write_text(body,encoding='utf-8')
            entry=dict(title=book['title'],author=book['author'],gutenberg_id=gid,source_url=page,download_url=url,
                       group=book['group'],words=len(body.split()),characters=len(body),raw_sha256=hashlib.sha256(data).hexdigest(),removed_duplicate_paragraphs=duplicates)
            report.append(entry)
            print(f"OK: {book['title']} — {entry['words']:,} words",flush=True)
        except Exception as e:
            failed.append(dict(title=book['title'],error=str(e),source_url=page))
            print(f"FAILED: {book['title']}: {e}",file=sys.stderr,flush=True)
    summary=dict(books=report,failed=failed,total_words=sum(b['words'] for b in report),total_characters=sum(b['characters'] for b in report),
                 cleaning='Gutenberg wrapper removed; verified edition-specific prose bounds applied where configured; page/illustration markers removed; wrapped lines rejoined; exact normalized paragraphs of >=100 characters deduplicated. Other edition front matter/notes may remain.')
    (root/'prepared'/'download_report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    # Never silently publish a partial merged training corpus.
    if failed:
        old=root/'prepared'/'input_combined.txt'
        if old.exists():
            import time
            old.rename(root/'prepared'/('input_combined_previous_'+str(time.time_ns())+'.txt'))
        print('Some books failed. Successfully downloaded individual TXT files are retained. No new merged corpus was written. See download_report.json.',file=sys.stderr)
        raise SystemExit(1)
    if not report:raise SystemExit('No books enabled in sources.json')
    (root/'prepared'/'input_combined.txt').write_text('\n\n'.join(combined)+'\n',encoding='utf-8')
    with (root/'prepared'/'passages.jsonl').open('w',encoding='utf-8') as f:
        for item in paragraph_records:f.write(json.dumps(item,ensure_ascii=False)+'\n')
    # Group adjacent paragraphs in source order; reserve blocks for validation.
    # Exact long duplicates were already removed before this split.
    train, validation = [], []
    blocks=[]; current=[]; length=0; current_source=None
    for item in paragraph_records:
        if current and (item['source_id'] != current_source or length >= 12000):
            blocks.append('\n\n'.join(current)); current=[]; length=0
        current_source=item['source_id'];current.append(item['text']);length+=len(item['text'])
    if current: blocks.append('\n\n'.join(current))
    for i,block in enumerate(blocks):
        (validation if i % 10 == 5 else train).append(block)
    if not validation or not train: raise ValueError('Corpus is too small for the configured validation split.')
    (root/'prepared'/'train.txt').write_text('\n\n'.join(train),encoding='utf-8')
    (root/'prepared'/'validation.txt').write_text('\n\n'.join(validation),encoding='utf-8')
    summary['split']={'method':'approximately 10% contiguous 12k-character blocks reserved, every tenth block', 'train_characters':sum(map(len,train)),'validation_characters':sum(map(len,validation))}
    (root/'prepared'/'download_report.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(f"Complete: {len(report)} books, {summary['total_words']:,} words, {summary['total_characters']:,} characters.")
    print('Corpus: '+str(root/'prepared'/'input_combined.txt'))
    print('Inspect the cleaned text before replacing any training input. Original project files have not been modified.')

if __name__=='__main__':main()
