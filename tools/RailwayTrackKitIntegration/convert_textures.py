"""Stage Fallout 4 DDS and BGSM materials without touching source artwork."""
import importlib.util, json, struct, subprocess, hashlib
from pathlib import Path
import numpy as np
from PIL import Image
HERE=Path(__file__).resolve().parent
GAME=HERE.parents[1]
SOURCE=Path(r'E:\000UEProjects\Meshes\RailwayTrackKit\SM_Track_01_StandardStraight_12m\RealisticFinal')
STAGE=HERE/'staging'; TEX=STAGE/'Textures/RailwayTrackKit'; MAT=STAGE/'Materials/RailwayTrackKit'; RAW=HERE/'converted-source'
for p in (TEX,MAT,RAW):p.mkdir(parents=True,exist_ok=True)
spec=importlib.util.spec_from_file_location('bgsmaterial',GAME/'Tools/BlenderAutoCollision/reference/pynifly-29.1.0/io_scene_nifly/pyn/bgsmaterial.py')
bg=importlib.util.module_from_spec(spec);spec.loader.exec_module(bg)
class Writer(bg.BGSMaterial):
 def read_field(self,name,t):
  v=getattr(self,name)
  if hasattr(t,'_length_'):
   if t._type_._type_=='c':self.dest.write(struct.pack('<'+str(t._length_)+'s',v))
   else:self.dest.write(struct.pack('<'+t._type_._type_*t._length_,*v))
  else:self.dest.write(struct.pack('<'+t._type_,v))
 def read_text(self,name,condition=True):
  if condition:
   raw=self.textures.get(name,'').encode()+b'\0';self.dest.write(struct.pack('<I',len(raw))+raw)
 def save(self,path):
  with path.open('wb') as f:self.dest=f;self._read(None)

MATERIALS={
 'M_Rail_TrafficPolished':('PolishedRail',(.99,.99,.99),.70),
 'M_Rail_WebOxide':('RailOxide',(1,1,1),.065),
 'M_Sleeper_WeatheredConcrete':('Concrete',(1,1,1),.04),
 'M_Clamp_OxidisedSpringSteel':('RailOxide',(1,1,1),.065),
 'M_Screw_OxidisedSteel':('RailOxide',(1,1,1),.065),
 'M_Pad_Elastomer':('Elastomer',(1,1,1),.025),
 'M_Guide_Polymer':('GuidePolymer',(1,1,1),.04),
 'M_Ballast_GreyMineral':('BallastMineral',(1,1,1),.04),
 'M_Ballast_LightMineral':('BallastMineral',(1.17,1.16,1.12),.04),
 'M_Ballast_DarkMineral':('BallastMineral',(.67,.70,.72),.04),
 'M_Ballast_WarmMineral':('BallastMineral',(.95,.82,.67),.04),
 'M_CastMark_Concrete':('Concrete',(.53,.53,.51),.04),
}
def decode_srgb(a):return np.where(a<=.04045,a/12.92,((a+.055)/1.055)**2.4)
def encode_srgb(a):return np.where(a<=.0031308,a*12.92,1.055*np.maximum(a,0)**(1/2.4)-.055)
manifest={'source':str(SOURCE),'resolution':[1024,1024],'converter':str(GAME/'Tools/Elric/texconv.exe'),'materials':{},'textures':[], 'notes':['Source artwork unchanged. Albedo tint nodes baked into conversion copies in linear space.','Diffuse BC7 sRGB; normal BC5 linear DirectX; spec/gloss BC5 linear.','Specular R=reflectance estimate; G=1-roughness; all textures have complete mip chains.']}
families={}
for mat,(family,tint,reflectance) in MATERIALS.items():
 key=(family,tint,reflectance)
 if key not in families:
  stem=mat.removeprefix('M_').lower()
  if family=='Elastomer':
   rng=np.random.default_rng(731);grain=rng.normal(0,.0012,(512,512,1))
   rgb=np.clip(encode_srgb(np.array([.018,.021,.019])+grain),0,1)
   base=Image.fromarray(np.uint8(rgb*255));normal=Image.new('RGB',(512,512),(128,128,255));rough=Image.new('L',(512,512),232)
  else:
   base=Image.open(SOURCE/'Textures'/f'T_{family}_BaseColor.png').convert('RGB')
   rgb=decode_srgb(np.asarray(base,dtype=np.float32)/255)*np.array(tint)
   base=Image.fromarray(np.uint8(np.clip(encode_srgb(rgb),0,1)*255))
   normal=Image.open(SOURCE/'Textures'/f'T_{family}_NormalDX.png').convert('RGB')
   rough=Image.open(SOURCE/'Textures'/f'T_{family}_Roughness.png').convert('L')
  gloss=255-np.asarray(rough,dtype=np.uint8)
  smap=Image.fromarray(np.dstack((np.full_like(gloss,round(reflectance*255)),gloss,np.zeros_like(gloss))))
  for suffix,im,fmt in [('d',base,'BC7_UNORM'),('n',normal,'BC5_UNORM'),('s',smap,'BC5_UNORM')]:
   png=RAW/f'{stem}_{suffix}.png'; im.save(png)
   cmd=[str(GAME/'Tools/Elric/texconv.exe'),'-nologo','-w','1024','-h','1024','-m','0','-f',fmt,'-dx10','-wrap','-o',str(TEX),str(png)]
   if suffix=='d':cmd.insert(1,'-srgb')
   p=subprocess.run(cmd,capture_output=True,text=True)
   (HERE/'dds-conversion.log').open('a',encoding='utf-8').write(p.stdout+'\n'+p.stderr)
   if p.returncode:raise RuntimeError(p.stdout+'\n'+p.stderr)
   dds=TEX/f'{stem}_{suffix}.dds';raw=dds.read_bytes()
   assert raw[:4]==b'DDS ' and raw[84:88]==b'DX10'
   height,width=struct.unpack_from('<II',raw,12);mips=struct.unpack_from('<I',raw,28)[0];dxgi=struct.unpack_from('<I',raw,128)[0]
   assert (width,height,mips)==(1024,1024,11) and dxgi==(98 if suffix=='d' else 83)
   manifest['textures'].append(dict(path=str(dds.relative_to(STAGE)),width=width,height=height,mips=mips,dxgi_format=dxgi,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest()))
  families[key]=stem
 stem=families[key]
 m=Writer();m.specularEnabled=True;m.specularColor=(1,1,1);m.specularMult=1.;m.smoothness=1.;m.receiveShadows=True;m.castShadows=True;m.anisoLighting=family=='PolishedRail'
 m.textures={'Diffuse':f'RailwayTrackKit\\{stem}_d.dds','Normal':f'RailwayTrackKit\\{stem}_n.dds','Specular':f'RailwayTrackKit\\{stem}_s.dds'}
 output=MAT/(mat+'.bgsm');m.save(output)
 read=bg.BGSMaterial(str(output));assert read.signature==b'BGSM' and read.version==2
 assert read.textures==m.textures and read.zbufferwrite and read.zbuffertest and read.specularEnabled
 manifest['materials'][mat]={'path':str(output.relative_to(STAGE)),'shader_path':'Materials\\RailwayTrackKit\\'+output.name,'textures':m.textures,'source_family':family,'linear_albedo_tint':tint,'reflectance_estimate':reflectance}
(HERE/'material-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
print(json.dumps({'textures':len(manifest['textures']),'materials':len(manifest['materials']),'status':'PASS'},indent=2))
