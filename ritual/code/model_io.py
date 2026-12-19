"""Model loading, source retrieval and prompt construction. No external AI API."""
import contextlib
import io
import hashlib
import json
import re
import secrets
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def config():return json.loads((ROOT/'config/ritual.json').read_text(encoding='utf-8'))
def model_directory(cfg):return (ROOT/cfg['model']['directory']).resolve()
def normalize(text):
    return str(text).translate(str.maketrans({'‘':"'",'’':"'",'“':'"','”':'"','—':'--','–':'-','\xa0':' '}))
def retrieve(word, path=None):
    word=' '.join(str(word).strip().lower().split())
    if not re.fullmatch(r"[a-z]+(?:[ '-][a-z]+){0,2}",word) or len(word)>48:
        raise ValueError('Leave one short English word or phrase, using letters and spaces.')
    path=path or ROOT/'texts/prepared/passages.jsonl'
    if not path.exists():raise FileNotFoundError('The literary corpus is not ready. Run prepare_books.py first.')
    pattern=re.compile(r'\b'+re.escape(word)+r'\b',re.I)
    matches=[]
    with path.open(encoding='utf-8') as f:
        for line in f:
            passage=json.loads(line)
            m=pattern.search(passage['text'])
            if m:
                # Keep a source excerpt around the actual matching phrase.
                start=max(0,m.start()-55);end=min(len(passage['text']),m.end()+70)
                if start:
                    space=passage['text'].find(' ',start,m.start())
                    if space!=-1:start=space+1
                if end<len(passage['text']):
                    space=passage['text'].rfind(' ',m.end(),end)
                    if space!=-1:end=space
                passage['excerpt']=passage['text'][start:end].strip()
                passage['match_offset']=m.start()-start
                matches.append(passage)
    if not matches:raise ValueError('No passage contains this image yet. Try a different word, such as space, hand, light, or silence.')
    return secrets.choice(matches)

def retrieve_letter(letter,path=None):
    if not re.fullmatch(r'[A-Za-z]',letter):raise ValueError('Enter exactly one English letter, A–Z.')
    pattern=re.compile(r'\b'+re.escape(letter)+r'[a-z]*',re.I)
    matches=[]
    with (path or ROOT/'texts/prepared/passages.jsonl').open(encoding='utf-8') as f:
        for line in f:
            passage=json.loads(line)
            match=pattern.search(passage['text'])
            if match:
                start=passage['text'].rfind(' ',0,max(0,match.start()-35))+1
                end=passage['text'].find(' ',match.end()+65)
                if end<0:end=len(passage['text'])
                passage['excerpt']=passage['text'][start:end].strip()
                matches.append(passage)
    if not matches:raise ValueError('No source passage is available for this letter.')
    return secrets.choice(matches)

def prompt_for(passage,opening,chars,block_size,word):
    # The selected source REALLY enters the model's finite context window.
    allowed=set(chars)
    excerpt=''.join(c for c in normalize(passage['excerpt']) if c in allowed)
    opening=normalize(opening)
    if set(opening)-allowed:raise ValueError('The model vocabulary cannot encode this ritual opening. Check the trained model and ritual.json.')
    room=block_size-len(opening)-1
    if room<len(word):raise ValueError('Model context is too short for this image and opening.')
    match=re.search(re.escape(word),excerpt,re.I)
    if not match:raise ValueError('The selected source word cannot be encoded by this model.')
    left=max(0,match.start()-room//3)
    left=min(left,max(0,len(excerpt)-room))
    right=min(len(excerpt),left+room)
    if left>0 and excerpt[left-1:left] != ' ':
        boundary=excerpt.find(' ',left,match.start())
        if boundary!=-1:left=boundary+1
    if right<len(excerpt) and excerpt[right:right+1]!=' ':
        boundary=excerpt.rfind(' ',match.end(),right)
        if boundary!=-1:right=boundary
    short=excerpt[left:right].strip()
    if word.lower() not in short.lower():raise ValueError('The source image was cropped out of the prompt. Use a shorter image.')
    return short+'\n'+opening,short

def display_sentence(raw,prompt,opening,max_words):
    continuation=re.sub(r'\s+',' ',raw[len(prompt):]).rstrip()
    if opening.endswith(' '):continuation=continuation.lstrip()
    if not continuation:raise ValueError('The model returned no continuation. Please try again.')
    end=re.search(r'[.!?](?:["\u201d\u2019\']?)(?:\s|$)',continuation)
    if end and len(continuation[:end.end()].split())<=max_words:return opening+continuation[:end.end()].rstrip(),False
    return opening+(' ' if continuation.startswith(' ') and not opening.endswith(' ') else '')+' '.join(continuation.split()[:max_words]).rstrip(',;:')+'…',True

def generate_reading(request):
    import torch
    from mingpt.model import GPT
    cfg=config();folder=model_directory(cfg)
    if not (folder/'model.pt').exists():raise FileNotFoundError('The new literary model has not been trained yet. Prepare the books, then run train.py.')
    material=next((x for x in cfg['materials'] if x['id']==request.get('material')),None)
    if material is None:raise ValueError('Choose the material holding your trace.')
    letter=str(request.get('letter','')).strip().upper()
    if not re.fullmatch(r'[A-Z]',letter):raise ValueError('Enter exactly one English letter, A–Z.')
    word=letter
    passage=retrieve_letter(letter,ROOT/cfg['model'].get('corpus_directory','texts/prepared')/'passages.jsonl')
    chars=json.loads((folder/'vocab.json').read_text())
    values=json.loads((folder/'model-config.json').read_text())
    mc=GPT.get_default_config()
    for key in ('model_type','vocab_size','block_size','embd_pdrop','resid_pdrop','attn_pdrop'):setattr(mc,key,values[key])
    torch.set_num_threads(4)
    seed=secrets.randbelow(2**31);torch.manual_seed(seed)
    with contextlib.redirect_stdout(io.StringIO()):model=GPT(mc)
    weights=(folder/'model.pt').read_bytes()
    weight_hash=hashlib.sha256(weights).hexdigest()
    model.load_state_dict(torch.load(io.BytesIO(weights),map_location='cpu',weights_only=True));model.eval()
    opening=letter
    prompt,source_excerpt=prompt_for(passage,opening,chars,values['block_size'],word)
    stoi={c:i for i,c in enumerate(chars)}
    x=torch.tensor([[stoi[c] for c in prompt]],dtype=torch.long)
    with torch.no_grad():
        y=model.generate(x,int(cfg['model']['max_new_characters']),temperature=float(cfg['model']['temperature']),do_sample=True,top_k=min(int(cfg['model']['top_k']),len(chars)))[0]
    raw=''.join(chars[int(i)] for i in y)
    sentence,excerpt=display_sentence(raw,prompt,opening,int(cfg['model']['max_excerpt_words']))
    status=json.loads((folder/'status.json').read_text()) if (folder/'status.json').exists() else {}
    return dict(sentence=sentence,raw=raw,prompt=prompt,seed=seed,excerpt=excerpt,word=word,
                material=material['label'],letter=letter,opening=opening,
                source=dict(title=passage['title'],author=passage['author'],url=passage['source_url'],excerpt=source_excerpt),
                model=dict(name=folder.name,steps=status.get('completed_steps'),weights_sha256=weight_hash,initialization=status.get('initialization'),temperature=cfg['model']['temperature']))
