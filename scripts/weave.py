"""Cineweave / 映序 — film analysis, offline edit decisions and delivery."""
from pathlib import Path
import argparse
import importlib
import json
import os
import shutil
import subprocess
import sys
sys.dont_write_bytecode = True
os.environ.setdefault('OPENBLAS_NUM_THREADS','1')
if hasattr(sys.stdout,'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
    sys.stderr.reconfigure(encoding='utf-8')


def doctor():
    problems=[]
    info={'python':sys.version.split()[0]}
    if sys.version_info<(3,11):
        problems.append('Python >=3.11 needed')
    for name in ('ffmpeg','ffprobe'):
        if not shutil.which(name):
            problems.append(name+' missing on PATH')
            continue
        info[name]=subprocess.check_output([name,'-version'],timeout=20).decode('utf-8','replace').splitlines()[0]
    if 'ffmpeg' in info:
        enc=subprocess.check_output(['ffmpeg','-hide_banner','-encoders'],timeout=20)
        if b'libx264 ' not in enc or b' aac ' not in enc:
            problems.append('Use a build with libx264 and aac encoders.')
    for name in ('numpy','scipy','PIL','cv2'):
        try:
            mod=importlib.import_module(name)
            info[name]=mod.__version__
        except Exception as ex:
            problems.append(f'{name}: {ex}')
    try:
        info['optional_moderngl']=importlib.import_module('moderngl').__version__
    except (ImportError,OSError):
        info['optional_moderngl']=None
    if not problems:
        from cine_picture import font, font_path
        for cjk in (False,True):
            key='chinese_font' if cjk else 'latin_font'
            try:
                path=font_path('serif',cjk)
                font(path,48)
                info[key]=path
            except (ValueError,OSError) as ex:
                info[key]=f'Provide font_file before typesetting: {ex}'
    return dict(ok=not problems,**info,issues=problems)


def geometry(s):
    try:
        w,h=s.lower().replace('×','x').split('x')
        return (int(w),int(h))
    except Exception:
        raise argparse.ArgumentTypeError('Use 1920x1080 or 1080x1920')


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    commands=p.add_subparsers(dest='command',required=True)
    def task(name,help_,source=True,output=True):
        q=commands.add_parser(name,help=help_,description=help_)
        if source:
            q.add_argument('source',type=Path)
        if output:
            q.add_argument('-o','--out',type=Path,required=True)
        return q
    task('doctor','检查当前环境 / check dependencies',False,False)
    q=task('analyze','本地拆片，生成镜头候选、运动和声音报告 / measure a reference')
    q.add_argument('--max-seconds',type=float,default=300.)
    q.add_argument('--sample-fps',type=float,default=30.)
    q=task('flow','分析长镜头内的视觉变化、局部运动与停顿 / review sub-shot motion')
    q.add_argument('--max-seconds',type=float,default=180.)
    q.add_argument('--sample-fps',type=float,default=12.)
    q.add_argument('--min-gap',type=float,default=.6,help='Seconds between peaks')
    q.add_argument('--threshold',type=float,default=.049)
    q=task('trace','回看镜内运动，标记并导出节奏 / trace gestures and review their timing')
    q.add_argument('--flow',type=Path,required=True,help='motion.json from flow on the very same film')
    q.add_argument('--edit',type=Path,help='Optional edit with notes.camera, for authored cues instead of detected peaks')
    q.add_argument('--title')
    q.add_argument('--link-video',action='store_true',help='Link the local film for movement playback')
    q=task('guide','把手选动作时刻导出为独立节奏提示 / export reviewed event times')
    q.add_argument('--marks',required=True,help='Comma-separated event IDs, e.g. 1,4.start,8.end')
    q=task('pulse','分析独立的配乐 / estimate attacks and beats')
    q.add_argument('--seconds',type=float,default=180.)
    q=task('discover','列出公开网页的候选媒体 / list public media',False)
    q.add_argument('urls',nargs='+')
    q=task('collect','采集清单内已选公开媒体 / fetch approved direct files')
    q.add_argument('--budget-mb',type=int,default=512)
    q=task('selects','拆分长素材，列出可用时间段 / log scene choices')
    q.add_argument('--seconds',type=float,default=300.)
    q.add_argument('--sample-fps',type=float,default=12.)
    q.add_argument('--min-sec',type=float,default=.57)
    q.add_argument('--window',type=float,default=8.)
    q.add_argument('--size',type=geometry,default=(1920,1080))
    q=task('match','找可能顺接的下一镜 / suggest the next cut')
    q.add_argument('--after',required=True)
    q.add_argument('--by',choices=['shape','color','motion','contrast'],default='shape')
    q.add_argument('--limit',type=int,default=8)
    q=task('audition','按叙事需要比较多种候选镜头组合 / compare reviewed shot sequences')
    q.add_argument('--board',type=Path,required=True,help='Story slots and allowed choices')
    q.add_argument('--profile',type=Path)
    q.add_argument('--limit',type=int,default=3,help='Offer up to five edits')
    q=task('compare','放在一起回看几版试剪 / build a local audition room')
    q.add_argument('--labels',nargs='+',help='One short label per version, in ranking order')
    q.add_argument('--slot',type=int,help='Initial shot, from 1')
    q.add_argument('--title',help='A question to compare the cuts')
    q.add_argument('--render-missing',action='store_true',help='Render missing option-N.mp4 files in the audition folder')
    q=task('catalog','请把参考片与素材分开 / index source files and select shots',False)
    q.add_argument('inputs',type=Path,nargs='+')
    q=task('plan','独立起剪，或按参考节奏生成 JSON 粗剪 / assemble a first cut',False)
    q.add_argument('inputs',nargs='*',type=Path)
    q.add_argument('--catalog',type=Path)
    q.add_argument('--pick',help='ordered IDs e.g. v01-005,v02-013 (overrides use)')
    q.add_argument('--look',default='archive',help='archive/launch/memoir/trailer/rush/collage/ink/signal/editorial/diary/sport/nature')
    q.add_argument('--title',default='')
    q.add_argument('--lock-cuts',action='store_true',help='Map each reviewed boundary to the nearest output frame. Supply the same number of shots, including title.')
    q.add_argument('--seconds',type=float)
    q.add_argument('--fps',type=int,default=24)
    q.add_argument('--size',type=geometry,default=(1920,1080))
    q.add_argument('--min-frames',type=int)
    refs=q.add_mutually_exclusive_group()
    refs.add_argument('--reference',type=Path,help='video analyzed in a new .study folder')
    refs.add_argument('--profile',type=Path,help='existing profile.json')
    q.add_argument('--max-seconds',type=float,default=300.)
    q.add_argument('--music',type=Path)
    q.add_argument('--voice',type=Path)
    q.add_argument('--beats',type=Path,help='JSON array of seconds or pulse report')
    q.add_argument('--silent',action='store_true')
    q.add_argument('--seed',type=int,default=42)
    q=task('reel','从同一组素材剪成两种节奏的 24 秒发布片 / no inputs for an offline demo',False)
    q.add_argument('--catalog',type=Path,help='catalog.json or selects.json')
    q.add_argument('--pick',help='3–10 IDs in order, separated by commas')
    q.add_argument('--profile',type=Path,help='Optional reference pacing for the 4 s centre section')
    q.add_argument('--height',type=int,choices=[360,540,720,1080],default=720)
    q.add_argument('--opener',choices=['auto','needle','ink'],default='auto')
    q.add_argument('--brand',nargs=2,default=['映序','Cineweave'])
    q.add_argument('--cue',nargs=3,help='First command as left, chip, right')
    q.add_argument('--reply',default='换个节奏，慢一点')
    q.add_argument('--draft',action='store_true',help='Build plates, score and edit only')
    q=task('window','将三版实剪变成一部 24 秒的文字与运镜短片 / three rendered options to one film')
    q.add_argument('--lead',type=int,default=2,choices=(1,2,3))
    q.add_argument('--choice',type=int,default=3,choices=(1,2,3))
    q.add_argument('--prefix',default='这一刻，')
    q.add_argument('--labels',nargs=3,required=True,help='Three short labels in option-1,2,3 order')
    q.add_argument('--brand',nargs=2,default=['映序','选镜室'])
    q.add_argument('--height',type=int,choices=(360,540,720,1080),default=720)
    q.add_argument('--guide',type=Path,help='Optional guide JSON with twelve compatible reviewed event times')
    q.add_argument('--draft',action='store_true',help='Build motion, score and edit only')
    q=task('plate','多画面、粒子聚字、玻璃游标、发布动效 / grid, ink, needle, strip, poster, filament, window')
    q.add_argument('--replace',action='store_true')
    task('check','检查时间线与素材 / validate the edit',True,False)
    q=task('render','渲染 MP4 并逐帧解码核验 / export and inspect')
    q.add_argument('--short-side',type=int)
    q.add_argument('--crf',type=int,default=18)
    q.add_argument('--replace',action='store_true',help='update your own previous export')
    q=task('qc','检查现有视频 / decode an existing film')
    q.add_argument('--edit',type=Path,help='Verify timeline duration and fps; sample first/middle/last of every shot')
    q=task('rhythm','查看每个分界前后两帧，可对照参考节奏 / frame-pair timeline viewer')
    q.add_argument('--edit',type=Path,required=True)
    q.add_argument('--profile',type=Path,help='Original analysis data (no reference images are embedded)')
    q.add_argument('--span-frames',nargs=2,type=int,metavar=('START','STOP'),help='Reference mapping interval, e.g. 198 318 for a reel. Stop excluded.')
    q.add_argument('--link-video',action='store_true',help='Also link the master using a relative local path for playback')
    task('pack','打包时间线、媒体和显式链接的动效配方 / collect a local project')
    q=task('build','按链接的配方重建动效、收集媒体并导出 / rebuild plates and export a fresh project')
    q.add_argument('--draft',action='store_true',help='Create a working project without the final render')
    q.add_argument('--crf',type=int,default=18,help='Final H.264 quality, 12-32. Use original CRF to repeat an export.')
    return p


def run(a):
    if a.command=='doctor':
        return doctor()
    from cine_analyze import analyze,pulse_track
    from cine_base import read_json,save_json,catalog,ensure
    from cine_plan import plan
    from cine_project import load_project,package
    from cine_render import render,verify
    cmd=a.command
    out=getattr(a,'out',None)
    src=getattr(a,'source',None)
    def new(folder):
        ensure(not folder.exists() or (folder.is_dir() and not any(folder.iterdir())),
               f'Use a new or empty work directory: {folder}')
    if cmd in ('analyze','qc','catalog','selects','match','collect'):
        new(out)
    if cmd in ('plan','pulse','discover'):
        ensure(out.suffix.lower()=='.json' and not out.exists(),'Use a new .json file')
    if cmd=='discover':
        from cine_scout import discover
        return discover(a.urls,out)
    if cmd=='collect':
        from cine_scout import collect
        return collect(src,out,budget_mb=a.budget_mb)
    if cmd=='selects':
        from cine_select import selects
        return selects(src,out,seconds=a.seconds,sample_fps=a.sample_fps,min_sec=a.min_sec,window=a.window,size=a.size)
    if cmd=='audition':
        from cine_audition import audition
        return audition(src,a.board,out,profile=a.profile,limit=a.limit)
    if cmd=='compare':
        from cine_compare import compare
        return compare(src,out,slot=a.slot,labels=a.labels,title=a.title,render_missing=a.render_missing)
    if cmd=='match':
        from cine_select import match
        return match(src,a.after,out,method=a.by,limit=a.limit)
    if cmd=='analyze':
        r=analyze(src,out,max_seconds=a.max_seconds,sample_fps=a.sample_fps)
        return dict(profile=str(out/'profile.json'),seconds=r['duration'],shots=len(r['shots']),pace=r['pace'],
                    audio=r['audio'],onsets=len(r['onsets']),beats=len(r['beats']))
    if cmd=='flow':
        from cine_flow import flow
        return flow(src,out,max_seconds=a.max_seconds,sample_fps=a.sample_fps,gap=a.min_gap,threshold=a.threshold)
    if cmd=='trace':
        from cine_trace import trace
        return trace(src,a.flow,out,edit=a.edit,link=a.link_video,title=a.title)
    if cmd=='guide':
        from cine_flow import guide
        return guide(src,out,a.marks)
    if cmd=='pulse':
        r=pulse_track(src,a.seconds)
        save_json(out,r)
        return dict(output=str(out),onsets=len(r['onsets']),beats=len(r['beats']),**r['audio'])
    if cmd=='catalog':
        return catalog(a.inputs,out)
    if cmd=='plan':
        if a.reference:
            folder=out.with_suffix('.study')
            new(folder)
            analyze(a.reference,folder,max_seconds=a.max_seconds)
            a.profile=folder/'profile.json'
        beats=read_json(a.beats) if a.beats else None
        if isinstance(beats,dict):
            beats=beats.get('beats') or beats.get('onsets') or []
        return plan(a.inputs,out,look=a.look,title=a.title,seconds=a.seconds,fps=a.fps,size=a.size,
                    profile=a.profile,catalog_file=a.catalog,min_frames=a.min_frames,music=a.music,
                    voice=a.voice,silent=a.silent,seed=a.seed,beats=beats,pick=a.pick,lock_cuts=a.lock_cuts)
    if cmd=='reel':
        from cine_reel import reel
        return reel(out,catalog=a.catalog,pick=a.pick,profile=a.profile,height=a.height,brand=a.brand,
                    command=a.cue,reply=a.reply,opener=a.opener,draft=a.draft)
    if cmd=='window':
        from cine_window import make_window
        return make_window(src,out,lead=a.lead,choice=a.choice,prefix=a.prefix,labels=a.labels,brand=a.brand,
                           height=a.height,guide=a.guide,draft=a.draft)
    if cmd=='plate':
        from cine_plate import plate
        return plate(src,out,replace=a.replace)
    if cmd=='check':
        p,s,starts,n,w=load_project(src)
        return dict(ok=True,size=p['size'],fps=p['fps'],shots=len(starts),sources=len(s),frames=n,
                    seconds=n/p['fps'],warnings=w+p.get('notes',{}).get('warnings',[]))
    if cmd=='render':
        return render(src,out,short_side=a.short_side,quality=a.crf,replace=a.replace)
    if cmd=='qc':
        if a.edit:
            p,s,starts,n,w=load_project(a.edit)
            return verify(src,out,cuts=starts,expected=n,expect_audio=p.get('audio') is not None,expect_fps=p['fps'])
        return verify(src,out)
    if cmd=='build':
        from cine_bundle import transfer
        return transfer(src,out,rebuild=True,draft=a.draft,quality=a.crf)
    if cmd=='rhythm':
        from cine_rhythm import rhythm
        return rhythm(src,a.edit,out,profile=a.profile,span=a.span_frames,link=a.link_video)
    if cmd=='pack':
        return package(src,out)
    raise ValueError(cmd)


def main():
    try:
        result=run(parser().parse_args())
        print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))
        return 0 if result.get('ok',True) else 1
    except Exception as error:
        if os.getenv('CINEWEAVE_TRACE'):
            raise
        extra=''
        if isinstance(error,subprocess.CalledProcessError) and error.stderr:
            extra=' '+error.stderr.decode('utf-8','replace')[-600:]
        print(f'Cineweave / {type(error).__name__}: {error}{extra}',file=sys.stderr)
        return 2


if __name__=='__main__':
    sys.exit(main())
