"""Batch local speech for cartoon shots, using the optional SmartEdit MMS environment."""
import json
import sys
import wave
from pathlib import Path


def main(folder):
    import torch
    from transformers import VitsModel, AutoTokenizer
    torch.set_num_threads(4)
    request=json.loads((folder/'request.json').read_text('utf8'))
    path=request['model']
    tokenizer=AutoTokenizer.from_pretrained(path,local_files_only=True)
    model=VitsModel.from_pretrained(path,local_files_only=True).eval()
    capture=[]
    model.duration_predictor.register_forward_hook(lambda m,args,out: capture.append(out.detach()))
    for i,line in enumerate(request['lines']):
        torch.manual_seed(27+i)
        tokens=tokenizer(line,return_tensors='pt')
        if not 3<=tokens.input_ids.shape[1]<=1200:
            raise ValueError('Use a shorter line in the selected voice language.')
        with torch.inference_mode():
            audio=model(**tokens).waveform[0].cpu().numpy()
        rate=model.config.sampling_rate
        duration=len(audio)/rate
        spans=(capture.pop().exp()/model.speaking_rate).ceil().flatten().cumsum(0)
        boundaries=[0.0]+[float(spans[n]/spans[-1])*duration for n,t in enumerate(tokens.input_ids[0].tolist())
                         if t==tokenizer.get_vocab().get(' ')]+[duration]
        words=line.split()
        if len(boundaries)!=len(words)+1:
            raise ValueError('Use words in the selected language.')
        timing=[dict(text=w,start=a,end=b) for w,a,b in zip(words,boundaries,boundaries[1:])]
        (folder/f'{i}.json').write_text(json.dumps(timing),encoding='utf8')
        with wave.open(str(folder/f'{i}.wav'),'wb') as f:
            f.setparams((1,2,rate,0,'NONE',''))
            f.writeframes((audio.clip(-1,1)*32000).astype('<i2').tobytes())


if __name__=='__main__':
    main(Path(sys.argv[1]))
