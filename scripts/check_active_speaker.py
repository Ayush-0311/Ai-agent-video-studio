from pathlib import Path
import sys,tempfile
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/'backend'))
import main,studio,dub_media
from unittest.mock import patch
ff=main.FFMPEG_PATH
out=root/'output'
with tempfile.TemporaryDirectory(dir=out) as tmp:
    folder=Path(tmp)
    source=folder/'pair.mp4'
    studio.run([ff,'-v','error','-i',str(out/'Interview-English.mp4'),'-filter_complex',
        '[0:v]scale=640:360,fps=25,split[a][b];[b]trim=start_frame=25:end_frame=26,setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration=4[c];[a][c]hstack=shortest=1','-an','-t','4',str(source)])
    picks=[]
    idx=[]
    choose=dub_media.SpeakerTracker.choose
    def traced(self,gray,faces):
        box=choose(self,gray,faces)
        idx.append(len(faces))
        if box is not None and box[0]+box[2]/2>=gray.shape[1]/2:print('incorrect',len(idx),len(faces),self.previous[0][2])
        if box is not None:
            picks.append(int(box[0]+box[2]/2>=gray.shape[1]/2))
        return box
    with patch.object(dub_media.SpeakerTracker,'choose',traced),patch.object(studio,'event'),patch.object(studio,'checkpoint'):
        path,report=dub_media.lips(studio,'test',source,folder,out/'Interview-English.mp4',4)
    import cv2
    a,b=cv2.VideoCapture(str(source)),cv2.VideoCapture(str(path))
    error=[0.,0.]
    import numpy as np
    for _ in range(100):
        fa,fb=a.read()[1],b.read()[1]
        for side,delta in enumerate(np.hsplit(cv2.absdiff(fa,fb),2)):
            error[side]+=float(delta.mean())
    a.release()
    b.release()
    print(report,error,'wrong side',sum(picks))
    assert error[0]>error[1] and not sum(picks)
    assert report['multi_face_synced']>0
