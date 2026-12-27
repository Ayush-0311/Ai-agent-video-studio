"""Prompt-directed local character shots, rendered in an isolated Electron window."""
import base64
import hashlib
import colorsys
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
COLORS = dict(blue=0x3575dc, teal=0x195975, red=0xdc303d, purple=0x8242ca,
              pink=0xf788b7, orange=0xff802a, green=0x31b979, brown=0x995530,
              yellow=0xffbc1a, white=0xfff2de, black=0x292238, gold=0xffbf2a)
KINDS = dict(fox='fox|लोमड़ी|lomdi', rabbit='rabbit|bunny|खरगोश', cat='cat|kitten|बिल्ली',
             dog='dog|puppy|कुत्ता', bear='bear|भालू', dragon='dragon|ड्रैगन', wizard='wizard|जादूगर',
             princess='princess|राजकुमारी', girl='girl|woman|ladki|लड़की', boy='boy|ladka|लड़का',
             hero='hero|knight|योद्धा', person='human|man|child|बच्चा', ninja='ninja')
ACTIONS = dict(walk='walk|stroll|चल|chalta', run='run|sprint|दौड़|daud', jump='jump|hop|कूद|छलांग',
               dance='danc|नाच|nach', wave='wav|हाथ हिला|bye', look='look|find|discover|spot|sees|देख|मिल')
WORDS = dict(walk=('The journey begins.', 'सफर शुरू हुआ।'),run=('Off we go!', 'चलो दौड़ें!'),
             jump=('Up into the air!', 'ऊँची छलांग!'),dance=('Time to dance!', 'अब नाचने का समय है।'),
             wave=('See you soon!', 'फिर मिलेंगे!'),look=('What is that?', 'वह क्या है?'),
             idle=('A quiet moment.', 'एक शांत पल।'))

def model_path(text):
    match = re.search(r'@([a-zA-Z0-9_-]{1,60})\.glb\b',text,re.I)
    if not match and '.glb' in text.lower():
        raise ValueError('Use @Name.glb with letters, digits, underscores or hyphens.')
    if match:
        file = ROOT/'characters'/(match[1]+'.glb')
        if not file.is_file() or file.is_symlink() or file.stat().st_size>32*1024**2:
            raise ValueError('Place your self-contained GLB (up to 32 MB) in SmartEdit/characters.')
        return file

def normalize(text):
    translations = {
        'khargosh|kharagosh':'rabbit','billi':'cat','bhalu':'bear','ladki':'girl',
        'ladka':'boy','lomdi':'fox','jadugar':'wizard','laal|lal':'red',
        'neela|neeli|nila|nili':'blue','peela|pila|peeli':'yellow','gulabi':'pink',
        'hara|hari':'green','safed':'white','baingani':'purple','raat':'night',
        'barf|barfili':'snow','gaon|gaav|गाँव|गांव':'village','tara|taara|तारा':'star',
        'titli|तितली':'butterfly','samundar|समुद्र':'beach',
        'chalta|chalti|chale':'walk','dekhta|dekhti|dekhe':'look',
        'koodta|koodti|kude|kood':'jump','haath hilata|haath hilati':'wave',
        'udta|udti|udta hai|उड़ता|उड़ती':'fly'}
    for pattern,word in translations.items():
        text=re.sub(r'(?<!\w)(?:'+pattern+r')(?!\w)',word,text,flags=re.I)
    return text

ACTIONS['fly']='flies|fly|soar|उड़'
WORDS['fly']=('Above the treetops!', 'पेड़ों के ऊपर!')

BATTLE=r'\b(?:fight(?:s|ing)?|sparring|battle|duel|combat|karate|punch|kick|ladai|ladayi|yudh)\b|लड़ाई|लड़ते|मुक़ाबला|युद्ध'

def battle(text):
    return bool(re.search(BATTLE,text,re.I) and not re.search(r'\b(?:no|without|avoid)\s+(?:a\s+)?(?:fight|battle|violence)',text,re.I))

def duel_plan(project,text,labels):
    if '.glb' in text.lower():
        raise ValueError('Duel mode uses two generated characters. Remove the GLB reference for this shot.')
    fighters=re.split(r'\s+(?:vs\.?|versus|against|and|aur|और|से|fights?)\s+',text,maxsplit=1,flags=re.I)
    if len(fighters)<2:
        fighters.append('indigo moon guardian with silver horns')
    script=[('guard','Ready, my friend?', 'तैयार हो दोस्त?'),
            ('strike','My turn now!', 'अब मेरी बारी है!'),
            ('evade','Nice dodge!', 'वाह, क्या बचाव था!'),
            ('bow','Let us play again!', 'चलो, फिर से खेलें!')]
    if re.search(r'kick|karate|लात',text,re.I) or project.duration>=15:
        script.insert(-1,('kick','Watch my next move!', 'अब ये देखो!'))
    if len(labels)>len(script):
        raise ValueError('Use one line per duel shot.')
    return [(labels[i] if i<len(labels) else line[1+int(project.language=='hi')],
             line[0]+' | '+fighters[0][:1000]+' vs '+fighters[1][:1000])
             for i,line in enumerate(script)]

def design(text):
    # A stable palette and proportions for previously unseen character descriptions.
    key=hashlib.sha256(text.strip().lower().encode()).digest()
    def pigment(i):
        return int.from_bytes(bytes(round(255*v) for v in colorsys.hsv_to_rgb((key[0]/256+i)%1,.65,.9)),'big')
    def tint(value):
        return next((COLORS[c] for c in COLORS if re.search(r'\b'+c+r'\b',value)),pigment(0))
    return dict(body=tint(text),coat=pigment(.51),scarf=pigment(.12),
                wide=.84+key[1]/800,tall=.91+key[2]/1500,
                horns=bool(re.search('horn|सींग|demon',text)),spikes=bool(re.search('spik|flame|fire|आग',text)),
                armor=bool(re.search('armo[u]?r|knight|guardian|warrior|योद्धा|कवच',text)),
                crest=key[3]%5+2,ears=.55+key[4]/245)

def direct(project,ask):
    # Only validated descriptive fields can reach the renderer.
    limit=min(30,project.duration//2)
    system="""Design an original single-character 3D cartoon. Describe a new hero using color, horns, spikes, wings, armor, hat, crown and clothing as appropriate. Return JSON with character (English description including species, colors and clothing) and shots (array of objects with action, place, night, prop, line). Keep one consistent hero. Preserve explicit actions in order. Invent a beginning, discovery and ending for short ideas. Use only actions walk, run, jump, wave, look, dance, fly, idle. Places forest, snow, village, beach. Prop star, butterfly or none. Night is boolean. Write concise spoken story lines in requested language without stage directions. No code, URLs or filenames. Optional recognizable body shapes include: """+', '.join(KINDS)
    data=ask(system,json.dumps(dict(idea=project.prompt,language=project.language,
             seconds=project.duration,preferred_shots=min(limit,max(3,round(project.duration/4))),
             maximum_shots=limit),ensure_ascii=False),timeout=40)
    hero=data['character']
    shots=data['shots']
    if not isinstance(hero,str) or not 1<=len(hero)<=250 or re.search(r'[@|.]',hero) or not 1<=len(shots)<=limit:
        raise ValueError('Invalid character or shot count')
    result=[]
    for shot in shots:
        action,place,prop,line=map(shot.get,('action','place','prop','line'))
        if (action not in WORDS or place not in ('forest','snow','beach','village')
            or prop not in ('star','butterfly','none') or not isinstance(line,str)
            or not 1<=len(line.strip())<=300 or type(shot.get('night')) is not bool):
            raise ValueError('Unsupported shot')
        result.append((line.strip(),f"{action} | {hero} {place} {prop} "+('night' if shot['night'] else 'day')))
    return result

def plan(project):
    text = project.prompt.strip()
    model_path(text)
    directions=re.sub(r'["“][^"”]*["”]', ' ', text)
    commands=re.sub(r'@[a-zA-Z0-9_-]+\.glb\b','',directions,flags=re.I)
    commands=normalize(commands)
    shots = sorted((m.start(),action) for action,pattern in ACTIONS.items()
                   for m in re.finditer(r'(?<![a-z])(?:'+pattern+')',commands,re.I))
    labels=re.findall(r'["“]([^"”]{1,300})["”]',text)
    limit=min(30,project.duration//2)
    if battle(commands):
        return duel_plan(project,commands,labels)
    if len(shots)>limit or len(labels)>limit:
        raise ValueError('Allow at least two seconds per action, up to 30 actions.')
    implicit=not shots
    if implicit:
        sequence=['walk','look','fly' if re.search('dragon|wing|पंख',commands,re.I) else 'jump','wave']
        if project.duration>=15:
            sequence.insert(-1,'dance')
        shots=[(0,a) for a in sequence[:limit]]
    while len(shots)<len(labels):
        shots.append((0,'idle'))
    model=re.search(r'@[\w-]+\.glb',directions,re.I)
    hero=(model[0]+' ' if model else '')+commands[:3600]
    if any(a=='fly' for _,a in shots):
        hero+=' wings'
    butterfly=bool(re.search('butterfly',commands,re.I))
    item=('तितली' if butterfly else 'तारा') if project.language=='hi' else ('butterfly' if butterfly else 'star')
    lines={'walk':('A tiny light flickered along the path.','रास्ते में एक नन्ही रोशनी चमकी।'),
           'look':(f'A little {item} appeared. Where did it come from?',f'अरे, ये {item} कहाँ से आया?' if not butterfly else 'अरे, ये तितली कहाँ से आई?'),
           'jump':('One big leap, and they were side by side!','एक ऊँची छलांग और दोनों साथ थे!'),
           'wave':('Until tomorrow, little friend!','कल फिर मिलेंगे, मेरे दोस्त!')}
    result=[]
    for i,(_,action) in enumerate(shots):
        narration=(lines.get(action,WORDS[action]) if implicit else WORDS[action])[project.language=='hi']
        visual=hero
        if implicit:
            visual=re.sub(r'butterfly|star|तारे','',hero,flags=re.I) if not model else hero
            if i:
                visual+=' butterfly' if butterfly else ' star'
        result.append((labels[i] if i<len(labels) else narration, action+' | '+visual))
    return result

def describe(brief):
    action,sep,text=brief.lower().partition(' | ')
    if not sep:
        text=brief.lower()
        action=next((key for key,v in ACTIONS.items() if re.search(v,text)),'idle')
    if action in ('guard','strike','evade','kick','bow') and ' vs ' in text:
        left,right=text.split(' vs ',1)
        a,b=describe('idle | '+left),describe('idle | '+right)
        return {**a,'action':action,'opponent':b,'night':a['night'] or b['night'],
                'village':a['village'] or b['village'],'star':False,'butterfly':False}
    for word,color in [('लाल','red'),('नीली','blue'),('नीला','blue'),('हरा','green'),('सफेद','white'),('गुलाबी','pink')]:
        text=text.replace(word,color)
    kind=next((k for k,v in KINDS.items() if re.search(r'(?<![a-z])(?:'+v+')(?![a-z])',text)), 'creature')
    skin={'fox':0xff802a,'cat':0xf8a058,'bear':0xb56b38,'dog':0xc88b48,'dragon':0x56bd86,
          'rabbit':0xffefd7,'creature':0x9b73e0}.get(kind,0xf4ae7b)
    def color(item,default):
        m=re.search(r'\b('+'|'.join(COLORS)+r')\s+(?:little |tiny )?(?:'+item+r')',text)
        return COLORS[m[1]] if m else default
    identity=re.sub(r'\b(?:forest|snow|beach|village)\s+(?:star|butterfly|none)\s+(?:night|day)$','',text).strip()
    features=design(identity)
    features.update(visor=bool(re.search(r'visor|goggles|चश्मा',identity)),
                    jetpack=bool(re.search(r'jet ?pack|जेटपैक',identity)),
                    antenna=bool(re.search(r'antenna|alien|एलियन',identity)))
    skin=features['body'] if kind=='creature' else skin
    return dict(features,kind=kind,action=action,body=color(KINDS.get(kind,'creature|monster')+'|fur|skin',skin),
                coat=color('coat|jacket|dress|hoodie|shirt|पोशाक',features['coat'] if kind=='creature' else 0x195975),
                scarf=color('scarf|मफलर',features['scarf'] if kind=='creature' else 0xe33946),hair=color('hair|बाल',0x412533),
                village='village' in text, beach='beach' in text, butterfly='butterfly' in text,
                night=bool(re.search('night|moon|रात',text)),snow=bool(re.search('snow|winter|बर्फ',text)),
                star=bool(re.search('star|तारा|तारे',text)),hat=bool(re.search(r'\bhat|टोपी',text)),
                wings=bool(re.search('wing|पंख',text)),crown=bool(re.search('crown|मुकुट',text)))

def local_runtime(language):
    code={'hi':'hin','en':'eng'}.get(language)
    if not code:
        return None
    managed=ROOT/'backend/studio-data/local-ai'
    model=managed/'voices'/language
    if (managed/'speech/ready').exists() and (managed/'speech/Scripts/python.exe').is_file() and all((model/n).is_file() for n in ('model.safetensors','config.json','tokenizer_config.json','vocab.json','special_tokens_map.json')):
        return managed/'speech/Scripts/python.exe',model
    python=Path(os.environ.get('SMARTEDIT_MMS_PYTHON',ROOT.parent/'.voice-test/Scripts/python.exe'))
    hub=Path(os.environ.get('SMARTEDIT_MMS_HUB',ROOT.parent/'.voice-model-cache/hub'))
    snapshots=hub/f'models--facebook--mms-tts-{code}'/'snapshots'
    model=next((m.parent for m in snapshots.glob('*/model.safetensors')),None)
    return (python,model) if python.is_file() and model else None


def speech_batch(project,cache,runtime,ff):
    import speech_timing
    python,model=runtime
    outputs={}
    missing={}
    for i,scene in enumerate(project.scenes):
        if scene.asset_id or scene.mute or not scene.text.strip():
            continue
        line=speech_timing.text_key(scene.text)
        key=hashlib.sha256(('mms-v1'+str(model)+line).encode()).hexdigest()
        path=cache/(key+'.wav')
        outputs[i]=path
        if not speech_timing.load(path,line):
            missing[path]=line
    if missing:
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            folder=Path(tmp)
            (folder/'request.json').write_text(json.dumps(dict(model=str(model),lines=list(missing.values()))),encoding='utf8')
            worker=Path(__file__).with_name('cartoon_speech.py')
            proc=subprocess.run([str(python),'-X','utf8',str(worker),tmp],capture_output=True,timeout=240)
            if proc.returncode:
                raise RuntimeError('Offline cartoon speech failed. Check the voice installation and match text to the selected language. '+proc.stderr.decode('utf8','replace')[-180:])
            for j,(path,line) in enumerate(missing.items()):
                words=json.loads((folder/f'{j}.json').read_text('utf8'))
                target=folder/f'{j}-norm.wav'
                subprocess.run([ff,'-v','error','-i',str(folder/f'{j}.wav'),'-af','loudnorm=I=-16:TP=-2:LRA=9','-ar','48000',str(target)],check=True)
                meta=dict(words=words,text=line,duration=words[-1]['end'],method='MMS durations',
                          audio_sha256=hashlib.sha256(target.read_bytes()).hexdigest())
                target.replace(path)
                speech_timing.sidecar(path).write_text(json.dumps(meta),encoding='utf8')
    return outputs


def render(ff,path,w,h,seconds,brief,check,speech=None):
    exe=ROOT/'node_modules/electron/dist'/('electron.exe' if os.name=='nt' else 'electron')
    if os.getenv('SMARTEDIT_ELECTRON'):
        exe=Path(os.environ['SMARTEDIT_ELECTRON'])
    if not exe.exists() or not (ROOT/'node_modules/three/build/three.module.js').exists():
        raise ValueError('Run SmartEdit setup again to install Electron and Three.js.')
    spec=dict(describe(brief),w=w,h=h,count=round(24*seconds),seconds=seconds)
    if speech and speech[0]:
        import numpy as np
        raw=subprocess.check_output([ff,'-v','error','-i',str(speech[0]),'-af',f'atempo={speech[1]}','-ac','1','-ar','12000','-f','f32le','-'])
        samples=np.frombuffer(raw,dtype='<f4')
        padded=np.zeros(spec['count']*500,dtype=np.float32)
        n=min(len(samples),len(padded))
        padded[:n]=samples[:n]
        spec['speech']=np.clip(np.sqrt(np.mean(padded.reshape(-1,500)**2,axis=1))*6,0,1).tolist()
    model=model_path(brief)
    if model:
        spec['glb']=base64.b64encode(model.read_bytes()).decode()
    with tempfile.TemporaryDirectory(dir=path.parent,ignore_cleanup_errors=True) as tmp:
        folder=Path(tmp)
        job=folder/'scene.json'
        job.write_text(json.dumps(spec),encoding='utf8')
        proc=subprocess.Popen([str(exe),'--smartedit-cartoon' if os.getenv('SMARTEDIT_ELECTRON') else str(ROOT/'scripts/cartoon.cjs'),tmp],
                              stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            started=time.time()
            while proc.poll() is None:
                check()
                progress=folder/'progress'
                if time.time()-(progress.stat().st_mtime if progress.exists() else started)>120:
                    raise RuntimeError('3D renderer stalled. Check graphics support.')
                time.sleep(.15)
            if proc.returncode:
                error=folder/'error.txt'
                raise RuntimeError(error.read_text(encoding='utf8')[:350] if error.exists() else 'Could not start 3D renderer.')
            subprocess.run([ff,'-v','error','-y','-framerate','24','-f','mjpeg','-i',str(folder/'frames.mjpg'),
                            '-c:v','libx264','-preset','veryfast','-crf','16','-pix_fmt','yuv420p',str(path)],check=True)
        finally:
            if proc.poll() is None:
                job.unlink(missing_ok=True)
                proc.terminate()
                proc.wait()
