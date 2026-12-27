"""Route specialist work through planning and the validated final timeline."""
import json
import re
import subprocess
from collections import Counter


def route(project, brief):
    if project.scene_mode != 'auto':
        return {}
    prompt = project.prompt.casefold()
    text = project.narration or project.captions
    routes = {}
    if text and not re.search(r'\b(no|without|skip) (?:a )?hook\b|बिना हुक', prompt):
        routes['viral_hook'] = 'Open scene one with a concrete question, outcome or tension. Pay it off in the final scene. No greeting or hype.'
    if text:
        routes['emotion_analysis'] = 'Match the requested tone. Build interest with short spoken sentences and land the ending calmly.'
    if project.generation_mode == 'avatar':
        routes['slide_generator'] = 'Write one useful slide heading and one to three concise takeaways per scene.'
        if not project.presenter_asset_id:
            routes['avatar_generator'] = 'Use the chosen presenter, separate from supporting images.'
    if project.generation_mode != 'motion':
        routes['broll_suggestion'] = 'Use concrete cutaways showing the spoken example in each supporting image. Vary framing between scenes.'
    dialogue = re.search(r'\b(dialogue|dialog|conversation|interview|two speakers|two people talking|baatcheet|samvad)\b|संवाद|बातचीत|इंटरव्यू',prompt)
    negative = re.search(r'\b(no|without|avoid|skip) (?:a |any )?(?:dialogue|dialog|conversation|interview)|single (?:speaker|narrator)|बिना संवाद|एक वक्ता',prompt)
    if text and dialogue and not negative and project.generation_mode != 'avatar':
        routes['conversation_mode'] = 'Write alternating turns between two speakers, one complete turn per scene. First asks, second responds. Do not write speaker labels.'
    return routes


def apply_plan(project, brief, routes, scenes, opening=None):
    """Only modify newly written scenes, before direction and semantic checks."""
    if project.scene_mode!='auto':
        return {}
    result = {'roles':list(routes), 'speakers':{}}
    if 'viral_hook' in routes and isinstance(opening,str) and opening.strip():
        opening=opening.strip()
        first=scenes[0]
        if not first.text.strip().casefold().startswith(opening.casefold()):
            revised=opening+' '+first.text.strip()
            if len(revised)>5000:
                raise ValueError('Shorten the opening scene.')
            first.text=revised
    if 'conversation_mode' in routes:
        if len(scenes)<2:
            raise ValueError('A conversation needs at least two alternating turns.')
        result['speakers']={s.id:i%2 for i,s in enumerate(scenes)}
    if 'slide_generator' in routes:
        for scene in scenes:
            sentences=[part.strip() for part in re.split(r'(?<=[.!?।])\s+',scene.text.strip()) if part.strip()]
            if sentences:
                if not scene.slide_title.strip():
                    scene.slide_title=' '.join(sentences[0].split()[:6])[:55]
                if not scene.slide_points:
                    scene.slide_points=[s if len(s)<=65 else s[:64].rsplit(' ',1)[0]+'…' for s in sentences[:3]]
            elif not scene.slide_title.strip() or not scene.slide_points:
                raise ValueError('Include a slide heading and at least one takeaway for each silent slide.')
    if 'avatar_generator' in routes:
        result['wardrobe']={'tutorial':'casual','promotion':'formal','story':'casual'}.get(brief.get('kind'),'studio')
    tone = str(brief.get('tone','')).casefold()
    if 'emotion_analysis' in routes:
        result['tone'] = ('calm' if re.search(r'calm|gentle|serious|sad|शांत|गंभीर',tone)
                          else 'energetic' if re.search(r'excit|energetic|upbeat|उत्साह',tone)
                          else 'natural')
    return result


def direct(scenes, plan, mode):
    framing = ('establishing composition','detail close-up','medium contextual view')
    mood = {'calm':'soft contrast and restrained composition',
            'energetic':'dynamic composition and crisp light'}.get(plan.get('tone'))
    for i,scene in enumerate(scenes):
        if scene.asset_id:
            continue
        cues=[]
        if 'broll_suggestion' in plan.get('roles',[]) and not (mode=='hybrid' and i==0):
            if not re.search(r'close.up|wide shot|medium shot|macro|aerial|overhead|establishing',scene.visual_prompt,re.I):
                cues.append(framing[i%len(framing)])
        if mood:
            cues.append(mood)
        if cues:
            extra = '. '+', '.join(cues)
            if len(scene.visual_prompt)+len(extra)<=4000:
                scene.visual_prompt+=extra


def speaker(project, scene, default):
    plan = project.production_notes.get('automatic_specialists',{})
    if not isinstance(plan,dict) or not isinstance(plan.get('speakers'),dict):
        return default
    if plan['speakers'].get(scene.id)==1:
        return 'female' if default=='male' else 'male'
    return default


def excerpt(timeline, total):
    # Choose whole adjacent scenes so a highlight never ends mid-scene.
    choices=[]
    for i,first in enumerate(timeline):
        for last in timeline[i:]:
            duration=last['end']-first['start']
            if duration>30:
                break
            if duration<5 or duration>=total-.1:
                continue
            score=abs(duration-15) + (0 if first['text'].strip() else 4)
            if re.search(r'[?？]', first['text']):
                score-=2
            if last['text'].rstrip().endswith(('.','!','।','?')):
                score-=1
            choices.append((score,first['start'],duration))
    return min(choices)[1:] if choices else None


FILES={'thumbnail':('thumbnail.jpg','image/jpeg'), 'publishing':('publishing.json','application/json'),
       'highlight':('highlight.mp4','video/mp4')}


def publish(project, timeline, folder, ff, run, probe, checkpoint, emit):
    """Optional outputs never replace the main MP4. No network or publishing."""
    total=timeline[-1]['end']
    text=' '.join(t['text'].strip() for t in timeline if t['text'].strip())
    title=' '.join(project.title.split())[:100]
    stop=set('the and are for that this with from your into you how can not its but our was has have will what when each about एक और यह है हैं को की का के में पर से लिए देते जैसे करती कैसे सीधे उसे आपके लेकिन इसलिए नहीं बिना जाती होता होते जाता पूरी'.split())
    tokens=re.findall(r'[\u0900-\u0963\u0966-\u097f]+|[^\W\d_]+',(title+' '+text).casefold())
    tags=[w for w,n in Counter(w for w in tokens if len(w)>2 and w not in stop).most_common(8)]
    meta={'title':title,'description':(text or title)[:500], 'tags':tags,
          'chapters':[{'seconds':s['start'],'title':(s['overlay_text'] or s['text'])[:80]} for s in timeline]}
    outputs={}
    def produce(role,key,action):
        checkpoint()
        path=folder/FILES[key][0]
        try:
            action(path)
            if not path.is_file() or not path.stat().st_size:
                raise ValueError('Empty output')
        except (OSError,RuntimeError,ValueError,subprocess.SubprocessError,KeyError) as exc:
            emit(role,'warning',f'Optional {key} unavailable ({type(exc).__name__}). Main MP4 retained.')
            return
        outputs[key]=path.name
        emit(role,'completed',f'Created {path.name}.')
    produce('SEO metadata','publishing',lambda path:path.write_text(json.dumps(meta,ensure_ascii=False,indent=2),'utf-8'))
    index,shot=max(enumerate(timeline),key=lambda pair:pair[1]['end']-pair[1]['start'])
    def thumbnail(path):
        # Use the composed scene before subtitle burn-in when available.
        source=folder/f'clip_{index:03}.mp4'
        midpoint=(shot['end']-shot['start'])/2
        if not source.is_file():
            source=folder/'final.mp4'
            midpoint+=shot['start']
        run([ff,'-v','error','-y','-ss',str(midpoint),'-i',str(source),
             '-frames:v','1','-q:v','2',str(path)],timeout=30)
        if not any(s['codec_type']=='video' for s in probe(path)['streams']):
            raise ValueError('Invalid frame')
    produce('Thumbnail generator','thumbnail',thumbnail)
    # Scene boundaries are rounded to milliseconds, including the final frame.
    selection=excerpt(timeline,total) if total>=20-1/30 else None
    if selection:
        start,length=selection
        def highlight(path):
            run([ff,'-v','error','-y','-ss',str(start),'-i',str(folder/'final.mp4'),'-t',str(length),
                 '-c:v','libx264','-preset','veryfast','-crf','19','-c:a','aac','-movflags','+faststart',str(path)],timeout=120)
            info=probe(path)
            if abs(float(info['format']['duration'])-length)>.15 or not {'audio','video'}<={s['codec_type'] for s in info['streams']}:
                raise ValueError('Invalid highlight')
        produce('Viral clip finder','highlight',highlight)
    checkpoint()
    return outputs
