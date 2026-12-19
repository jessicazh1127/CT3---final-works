"""Train the workshop's minGPT on the selected literary corpus, with validation."""
import argparse,hashlib,json,math,os,time
from pathlib import Path
import torch
from mingpt.model import GPT
from mingpt.trainer import Trainer
from model_io import ROOT,config

def atomic_save(value,path):
    temp=path.with_suffix('.tmp');torch.save(value,temp);os.replace(temp,path)

def main():
    cfg=config();tc=cfg['training']
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--steps',type=int,default=tc['steps'],help='Additional steps when resuming')
    p.add_argument('--out',type=Path,default=ROOT/cfg['model']['directory'])
    p.add_argument('--resume',action='store_true')
    p.add_argument('--init-from',type=Path,help='Start a NEW run from your own trained weights; remap characters and reset optimizer.')
    p.add_argument('--batch-size',type=int,default=tc['batch_size'])
    p.add_argument('--block-size',type=int,default=tc['block_size'])
    p.add_argument('--model-type',default=tc['model_type'])
    p.add_argument('--data-dir',type=Path,default=ROOT/cfg['model'].get('corpus_directory','texts/prepared'))
    args=p.parse_args()
    if min(args.steps,args.batch_size,args.block_size)<1:p.error('Steps, batch size and block size must be positive.')
    torch.set_num_threads(4);torch.manual_seed(3407)
    train_path=args.data_dir/'train.txt';valid_path=args.data_dir/'validation.txt'
    if not train_path.exists() or not valid_path.exists():p.error('Run prepare_books.py first. Both train.txt and validation.txt are required.')
    train_text=train_path.read_text(encoding='utf-8');valid_text=valid_path.read_text(encoding='utf-8')
    chars=sorted(set(train_text+valid_text))
    digest=hashlib.sha256((train_text+'\0'+valid_text).encode()).hexdigest()
    out=args.out.resolve();checkpoint=out/'checkpoint.pt'
    old=None;initialization=None;initial_state=None
    if args.resume and args.init_from:p.error('Choose --resume OR --init-from, not both.')
    if args.resume:
        if not checkpoint.exists():p.error('No full checkpoint found to resume.')
        old=torch.load(checkpoint,map_location='cpu',weights_only=True)
        if old['corpus_sha256']!=digest or old['vocab']!=chars:p.error('Corpus/vocabulary changed. Start a new output directory instead.')
        mc=GPT.get_default_config()
        for k in ('model_type','vocab_size','block_size','embd_pdrop','resid_pdrop','attn_pdrop'):setattr(mc,k,old['model_config'][k])
    else:
        if out.exists() and any(out.iterdir()):p.error('Output directory already contains files. Use --resume or a new --out directory.')
        mc=GPT.get_default_config();mc.model_type=args.model_type;mc.vocab_size=len(chars);mc.block_size=args.block_size
    if args.init_from:
        source=args.init_from.resolve();source_values=json.loads((source/'model-config.json').read_text())
        source_chars=json.loads((source/'vocab.json').read_text())
        initial_state=torch.load(source/'model.pt',map_location='cpu',weights_only=True)
        mc=GPT.get_default_config()
        for key in ('model_type','block_size','embd_pdrop','resid_pdrop','attn_pdrop'):setattr(mc,key,source_values[key])
        mc.vocab_size=len(chars)
        source_status=json.loads((source/'status.json').read_text()) if (source/'status.json').exists() else {}
        initialization=dict(method='own model weights, character embeddings remapped; fresh optimizer',source_directory=str(source),source_steps=source_status.get('completed_steps'),source_model_sha256=hashlib.sha256((source/'model.pt').read_bytes()).hexdigest(),new_characters=sorted(set(chars)-set(source_chars)),prior_corpus='Freud: The Interpretation of Dreams' if 'freud' in str(source).lower() or 'resume-smoke-test' in str(source) else 'See source training records')
    if initialization:
        source_report=source/'corpus-report.json'
        initialization['source_initialization']=source_status.get('initialization')
        if source_report.exists():initialization['prior_corpus']=[b['title'] for b in json.loads(source_report.read_text()).get('books',[])]
    if min(len(train_text),len(valid_text))<=mc.block_size:p.error('Both splits must be longer than the context window.')
    stoi={c:i for i,c in enumerate(chars)}
    train=torch.tensor([stoi[c] for c in train_text],dtype=torch.long)
    validation=torch.tensor([stoi[c] for c in valid_text],dtype=torch.long)
    model=GPT(mc)
    if initial_state is not None:
        target=model.state_dict();old_stoi={char:i for i,char in enumerate(source_chars)}
        with torch.no_grad():
            for key,value in target.items():
                if key in ('transformer.wte.weight','lm_head.weight'):
                    for j,char in enumerate(chars):
                        if char in old_stoi:value[j].copy_(initial_state[key][old_stoi[char]])
                elif initial_state[key].shape==value.shape:value.copy_(initial_state[key])
                else:raise ValueError('Incompatible source architecture: '+key)
        model.load_state_dict(target)
    opt_config=Trainer.get_default_config();opt_config.learning_rate=tc['learning_rate']
    optimizer=model.configure_optimizers(opt_config)
    completed=0;history=[]
    if old:
        model.load_state_dict(old['model']);optimizer.load_state_dict(old['optimizer']);completed=old['completed_steps'];history=old['history'];torch.set_rng_state(old['rng_state'])
    out.mkdir(parents=True,exist_ok=True)
    (out/'vocab.json').write_text(json.dumps(chars,ensure_ascii=False),encoding='utf-8')
    values=mc.to_dict();(out/'model-config.json').write_text(json.dumps(values,indent=2))
    (out/'training-config.json').write_text(json.dumps(dict(corpus_sha256=digest,source_repository='https://github.com/ConnectedCat/AlgorithmicDivination',training=tc,train_characters=len(train),validation_characters=len(validation),batch_size=args.batch_size,requested_steps=args.steps,data_directory=str(args.data_dir.resolve()),initialization=initialization or (old.get('initialization') if old else None)),indent=2))
    if (args.data_dir/'download_report.json').exists():
        (out/'corpus-report.json').write_text((args.data_dir/'download_report.json').read_text())
    def batch(data):
        ix=torch.randint(len(data)-mc.block_size,(args.batch_size,))
        return torch.stack([data[i:i+mc.block_size] for i in ix]),torch.stack([data[i+1:i+mc.block_size+1] for i in ix])
    @torch.no_grad()
    def evaluate():
        rng=torch.get_rng_state();torch.manual_seed(2026);model.eval();losses=[]
        for _ in range(8):
            x,y=batch(validation);_,loss=model(x,y);losses.append(loss.item())
        torch.set_rng_state(rng);model.train();return sum(losses)/len(losses)
    @torch.no_grad()
    def sample():
        rng=torch.get_rng_state();model.eval()
        for seed in (12,42):
            for prompt in ('A','I','S'):
                torch.manual_seed(seed);x=torch.tensor([[stoi[c] for c in prompt]])
                y=model.generate(x,120,temperature=.7,do_sample=True,top_k=min(20,len(chars)))[0]
                with (out/'samples.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(dict(step=completed,seed=seed,prompt=prompt,raw=''.join(chars[int(i)] for i in y)))+'\n')
        torch.set_rng_state(rng);model.train()
    best=old.get('best_validation',float('inf')) if old else float('inf')
    last_validation=None;last_loss=None
    def save(state):
        atomic_save(model.state_dict(),out/'model.pt')
        atomic_save(dict(model=model.state_dict(),optimizer=optimizer.state_dict(),rng_state=torch.get_rng_state(),completed_steps=completed,history=history,model_config=values,vocab=chars,corpus_sha256=digest,best_validation=best,initialization=initialization or (old.get('initialization') if old else None)),checkpoint)
        (out/'status.json').write_text(json.dumps(dict(completed_steps=completed,state=state,initialization=initialization or (old.get('initialization') if old else None),last_training_loss=last_loss,last_validation_loss=last_validation,corpus_sha256=digest),indent=2))
        (out/'training-log.json').write_text(json.dumps(history,indent=2))
    model.train();began=time.monotonic();start_step=completed
    print(f'Training on {len(train):,} characters; validation {len(validation):,}; output {out}',flush=True)
    try:
        for _ in range(args.steps):
            x,y=batch(train);optimizer.zero_grad(set_to_none=True);_,loss=model(x,y)
            if not torch.isfinite(loss):raise RuntimeError('Non-finite loss; stopping training.')
            loss.backward();torch.nn.utils.clip_grad_norm_(model.parameters(),1.0);optimizer.step();completed+=1;last_loss=float(loss.item())
            if completed%100==0 or completed==start_step+1:
                last_validation=evaluate();row=dict(step=completed,training_loss=last_loss,validation_loss=last_validation,seconds=round(time.monotonic()-began,2));history.append(row)
                print(json.dumps(row),flush=True)
                if last_validation<best:best=last_validation;atomic_save(model.state_dict(),out/'best-model.pt')
            if completed%int(tc['checkpoint_every'])==0:save('training');sample()
    except KeyboardInterrupt:
        if completed>start_step:save('interrupted')
        print('Interrupted; completed updates saved.',flush=True);return
    except Exception:
        if completed>start_step:save('failed')
        raise
    save('completed');sample();print(f'Complete: {completed} total steps. Review validation loss and samples before choosing a model.',flush=True)
if __name__=='__main__':main()
