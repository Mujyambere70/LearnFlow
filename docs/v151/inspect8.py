import fitz,glob,json,sys,re
from pathlib import Path
from PIL import Image,ImageDraw
d=fitz.open(glob.glob('output/v1.5.1/*.pdf')[0])
toc=[]
for i,p in enumerate(d):
 t=' '.join(p.get_text().splitlines()[2:]); m=re.match('CHAPTER +([0-9]+)',t)
 if m and int(m[1])==len(toc)+1:toc.append(i+1)
 if not m and i>0: print('Check spill',i+1,t[:120])
print(len(d),toc)
assert len(toc)==10
if 'second' in sys.argv:
 assert toc==json.loads(Path('qa8/toc.json').read_text())
 assert set(x['uri'] for x in d[-1].get_links())==set(q[1] for q in json.load(open('refs8.json')))
 print('TOC verified',d[0].get_text().split('Contents')[-1][:310])
else:
 Path('qa8/toc.json').write_text(json.dumps(toc))
 sys.exit(0)
for j in range(0,len(d),12):
 im=Image.new('RGB',(880,3*322),'#cbdbdf')
 for k in range(min(12,len(d)-j)):
  pix=d[j+k].get_pixmap(matrix=fitz.Matrix(.36,.36),alpha=False)
  page=Image.frombytes("RGB",[pix.width,pix.height],pix.samples)
  im.paste(page,((k%4)*220+2,k//4*322+2)); ImageDraw.Draw(im).text(((k%4)*220+3,k//4*322+306),str(j+k+1),fill='#182e39')
 im.save('qa8/pages'+str(j)+'.jpg',quality=90)
