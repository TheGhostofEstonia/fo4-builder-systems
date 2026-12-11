"""Native LAND encoding and actual staged WRLD/CELL/STAT record validation."""
from pathlib import Path
import hashlib,json,math,struct,sys,tempfile,unittest,zlib
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import worldspace
from heightmap import Heightmap,load,load_rgb,save_png16
from worldspace import encode_heights,decode_heights,records,land_payload,land_layers

class HeightEncodingTests(unittest.TestCase):
    def test_native_delta_roundtrip_and_quantization(self):
        heights=[[100+3*x+5*y for x in range(33)] for y in range(33)]
        raw=encode_heights(heights);self.assertEqual(len(raw),1096);decoded=decode_heights(raw)
        self.assertLessEqual(max(abs(a-b) for row1,row2 in zip(heights,decoded) for a,b in zip(row1,row2)),4)
        self.assertEqual(raw[4],0)
    def test_cell_seams_use_identical_global_samples(self):
        left=[[8*(x+y) for x in range(33)] for y in range(33)];right=[[8*(x+32+y) for x in range(33)] for y in range(33)]
        a,b=decode_heights(encode_heights(left)),decode_heights(encode_heights(right))
        self.assertEqual([row[-1] for row in a],[row[0] for row in b])
    def test_unrepresentable_native_step_rejected(self):
        heights=[[0]*33 for _ in range(33)];heights[0][1]=2000
        with self.assertRaisesRegex(ValueError,'delta range'):encode_heights(heights)
    def test_png16_preserves_lower_left_origin_and_precision(self):
        with tempfile.TemporaryDirectory() as tmp:
            values=[0,.125,.25,.5,.75,1];p=save_png16(Path(tmp)/'height.png',3,2,values);data=load(p)
            self.assertAlmostEqual(data.sample(0,0),0);self.assertAlmostEqual(data.sample(1,1),1)
            self.assertAlmostEqual(data.sample(0,1),.5,delta=1/65535)
            self.assertLessEqual(max(abs(a-b) for a,b in zip(values,data.values)),.5/65535+1e-7)
            self.assertAlmostEqual(data.sample(.5,.5),(.125+.75)/2,delta=1/65535)

def _fields(payload):
    """(signature, data) pairs of a LAND payload, in order."""
    out=[];at=0
    while at<len(payload):
        size,=struct.unpack_from('<H',payload,at+4);out.append((payload[at:at+4],payload[at+6:at+6+size]));at+=6+size
    return out

def _window(cell_x,cell_y,height):
    """35 x 35 window of a continuous height function, as worldspace.create samples it."""
    return [[height(cell_x*4096+i*128,cell_y*4096+j*128) for i in range(-1,34)] for j in range(-1,34)]

def _rgb_png(path,width,height,pixels):
    """Minimal 8-bit RGB PNG writer; pixels are rows of (r,g,b), top row first."""
    rows=b''.join(b'\0'+bytes(c for p in row for c in p) for row in pixels)
    def chunk(kind,data):return struct.pack('>I',len(data))+kind+data+struct.pack('>I',zlib.crc32(kind+data)&0xffffffff)
    path.write_bytes(b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))+chunk(b'IDAT',zlib.compress(rows))+chunk(b'IEND',b''))
    return path

class LandPayloadTests(unittest.TestCase):
    def test_normals_match_across_cell_edges(self):
        height=lambda x,y:400*math.sin(x/1500)+300*math.cos(y/1100)+0.02*x*y/128
        normals={}
        for cell in ((0,0),(1,0),(0,1)):
            vnml=dict(_fields(land_payload(_window(*cell,height))))[b'VNML']
            values=struct.unpack('<3267b',vnml);normals[cell]=[[values[(y*33+x)*3:(y*33+x)*3+3] for x in range(33)] for y in range(33)]
        self.assertEqual([row[32] for row in normals[(0,0)]],[row[0] for row in normals[(1,0)]])
        self.assertEqual(normals[(0,0)][32],normals[(0,1)][0])
    def test_flat_window_points_straight_up(self):
        vnml=dict(_fields(land_payload([[256]*35 for _ in range(35)])))[b'VNML']
        self.assertEqual(set(struct.unpack('<3267b',vnml)[2::3]),{127});self.assertEqual(set(struct.unpack('<3267b',vnml)[0::3]),{0})
    def test_layers_written_per_quadrant_with_shared_edges(self):
        grid=[[1.0 if x>=16 and y>=16 else 0.0 for x in range(33)] for y in range(33)]  # upper-right quadrant only
        fields=_fields(land_layers(0x21336,[(0x12345,grid)]))
        self.assertEqual([s for s,_ in fields].count(b'BTXT'),4)
        atxt=[struct.unpack('<IBBh',d) for s,d in fields if s==b'ATXT']
        # Row/column 16 is shared: quadrants 1 and 2 hold one edge, quadrant 0 the corner sample.
        self.assertEqual(sorted(q for _,q,_,_ in atxt),[0,1,2,3])
        vtxt={q:[struct.unpack_from('<HHf',d,i) for i in range(0,len(d),8)] for (_,q,_,_),d in zip(atxt,[d for s,d in fields if s==b'VTXT'])}
        self.assertEqual(len(vtxt[3]),289);self.assertEqual([p for p,_,_ in vtxt[0]],[288]);self.assertEqual(len(vtxt[1]),17);self.assertEqual(len(vtxt[2]),17)
        self.assertEqual(sorted(p for p,_,_ in vtxt[1]),[16*17+c for c in range(17)])  # bottom-right shares its top row
        self.assertEqual(sorted(p for p,_,_ in vtxt[2]),[r*17+16 for r in range(17)])  # top-left shares its right column
    def test_layer_limit_rejected(self):
        full=[[1.0]*33 for _ in range(33)]
        with self.assertRaisesRegex(ValueError,'texture layers'):land_layers(0x21336,[(0x100+i,full) for i in range(worldspace.MAX_LAYERS_PER_QUADRANT+1)])
    def test_vertex_colors_written_bottom_row_first(self):
        colors=[[(x*7,y*7,255) for x in range(33)] for y in range(33)]
        vclr=dict(_fields(land_payload([[0]*35 for _ in range(35)],colors=colors)))[b'VCLR']
        self.assertEqual(len(vclr),3267);self.assertEqual(vclr[:3],bytes((0,0,255)));self.assertEqual(vclr[-3:],bytes((224,224,255)))
    def test_rgb_png_sampled_lower_left(self):
        with tempfile.TemporaryDirectory() as tmp:
            image=load_rgb(_rgb_png(Path(tmp)/'c.png',2,2,[[(255,0,0),(0,255,0)],[(0,0,255),(255,255,255)]]))
            self.assertEqual(tuple(round(c) for c in image.sample(0,0)),(0,0,255))   # bottom-left pixel
            self.assertEqual(tuple(round(c) for c in image.sample(1,1)),(0,255,0))   # top-right pixel
            self.assertEqual(round(load(Path(tmp)/'c.png').sample(0,1)*255),54)       # luminance path still works
    def test_ltex_scan_reads_top_level_group(self):
        ltex=[worldspace._rec('LTEX',0x01000900+i,[('EDID',worldspace.zstr(f'Tex{i}'))]) for i in range(3)]
        stat=worldspace._rec('STAT',0x01000910,[])
        header=worldspace._rec('TES4',0,[('HEDR',struct.pack('<fII',1.0,0,0))])
        raw=worldspace.packed(header)+worldspace.group(b'STAT',0,worldspace.packed(stat))+worldspace.group(b'LTEX',0,b''.join(worldspace.packed(r) for r in ltex))
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'m.esm';path.write_bytes(raw)
            self.assertEqual(worldspace.ltex_form_ids(path),{0x01000900,0x01000901,0x01000902})

class WorldspaceIntegrationTests(unittest.TestCase):
    def test_persistent_cell_flag_matches_master_and_rejects_malformed_world(self):
        template=next(r for r in records(worldspace.GAME/'Data/Fallout4.esm',{b'CELL'}) if r.form_id==0x18aa2)
        self.assertEqual(template.flags&0x400,0x400)
        scope=((struct.pack('<I',0x01000800).hex(),1),)
        world=worldspace._rec('WRLD',0x01000800,[('EDID',worldspace.zstr('RegressionWorld'))])
        persistent=worldspace._rec('CELL',0x01000801,[('DATA',b'\x02\0')],flags=template.flags)
        persistent.groups=scope
        self.assertEqual(worldspace.validate_world_cells([world,persistent]),1)
        persistent.flags=0
        with self.assertRaisesRegex(ValueError,'Persistent record flag'):worldspace.validate_world_cells([world,persistent])
    def test_duplicate_exterior_cell_coordinates_rejected(self):
        world=worldspace._rec('WRLD',0x01000800,[('EDID',worldspace.zstr('DuplicateCells'))])
        scope=((struct.pack('<I',world.form_id).hex(),1),)
        persistent=worldspace._rec('CELL',0x01000801,[],flags=0x400);persistent.groups=scope
        cells=[]
        for form in (0x01000802,0x01000803):
            cell=worldspace._rec('CELL',form,[('XCLC',struct.pack('<iii',0,0,0))]);cell.groups=scope+(('00000000',4),('00000000',5));cells.append(cell)
        with self.assertRaisesRegex(ValueError,'Duplicate exterior'):worldspace.validate_world_cells([world,persistent]+cells)
    def test_landscape_capture_ignores_world_persistent_cell_at_same_coordinates(self):
        world=worldspace._rec('WRLD',0x01000800,[('EDID',worldspace.zstr('CaptureFixture'))])
        persistent=worldspace._rec('CELL',0x01000801,[('XCLC',struct.pack('<iii',0,0,0))],flags=0x400)
        cell=worldspace._rec('CELL',0x01000802,[('XCLC',struct.pack('<iii',0,0,0))])
        land=worldspace._rec('LAND',0x01000803,[('VHGT',encode_heights([[512]*33 for _ in range(33)]))])
        g=worldspace.group;p=worldspace.packed
        children=g(struct.pack('<I',cell.form_id),6,g(struct.pack('<I',cell.form_id),9,p(land)))
        raw=g(b'WRLD',0,p(world)+g(struct.pack('<I',world.form_id),1,p(persistent)+g(b'\0'*4,4,g(b'\0'*4,5,p(cell)+children))))
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/'fixture.esp';source.write_bytes(raw)
            report=worldspace.export_landscape(source,'CaptureFixture',[2048,2048],[2,2],Path(tmp)/'capture.png',3)
            self.assertEqual(report['height_range_game_units'],[512,513])
    def test_vanilla_exterior_labels_and_land_shape_match_encoder(self):
        source=worldspace.GAME/'Data/Fallout4.esm';matched=False;land_seen=False
        for record in records(source,{b'CELL',b'LAND'}):
            fields=dict(record.subs())
            if record.signature==b'LAND' and b'VHGT' in fields:
                self.assertEqual(len(fields[b'VHGT']),1096);self.assertEqual(len(decode_heights(fields[b'VHGT'])),33);land_seen=True
            if record.signature==b'CELL' and b'XCLC' in fields:
                block=next((label for label,kind in record.groups if kind==4),None);subblock=next((label for label,kind in record.groups if kind==5),None)
                if block and subblock:
                    x,y=struct.unpack('<ii',fields[b'XCLC'][:8]);self.assertEqual(struct.unpack('<hh',bytes.fromhex(block)),(y//32,x//32));self.assertEqual(struct.unpack('<hh',bytes.fromhex(subblock)),(y//8,x//8));matched=True
            if matched and land_seen:break
        self.assertTrue(matched);self.assertTrue(land_seen)
    def test_real_two_cell_heightmap_world_and_mesh_world(self):
        manifest=ROOT/'test-output/terrain-integration/build/terrain-manifest.json'
        if not manifest.exists():self.skipTest('Run the Blender terrain integration first')
        proof={};asset=json.loads(manifest.read_text());input_hashes={str(manifest):hashlib.sha256(manifest.read_bytes()).hexdigest()}
        for info in asset['files'].values():input_hashes[info['source']]=hashlib.sha256(Path(info['source']).read_bytes()).hexdigest()
        with tempfile.TemporaryDirectory() as tmp:
            work=Path(tmp);image=save_png16(work/'native-height.png',3,3,[0,.25,.5,.125,.375,.625,.25,.5,.75]);image_hash=hashlib.sha256(image.read_bytes()).hexdigest()
            native=work/'native.json';native.write_text(json.dumps({'id':'CKWNativeTest','terrain_mode':'heightmap','units_per_meter':70,'landscape':{'cells':[2,1],'start_cell':[-33,35],'heightmap':str(image),'height_range_m':[-10,20]}}));project_hash=hashlib.sha256(native.read_bytes()).hexdigest()
            with patch.object(worldspace,'ROOT',work):plan=worldspace.create(native)
            parsed=list(records(plan['plugin']));world=next(r for r in parsed if r.signature==b'WRLD');self.assertFalse(dict(world.subs())[b'DATA'][0]&0x10)
            self.assertEqual(sum(r.signature==b'CELL' and bool(r.flags&0x400) for r in parsed),1)
            cells={r.form_id:r for r in parsed if r.signature==b'CELL' and any(kind==4 for label,kind in r.groups)};lands=[r for r in parsed if r.signature==b'LAND'];self.assertEqual(len(cells),2);self.assertEqual(len(lands),2)
            grids={}
            for record in lands:
                parent=next(int.from_bytes(bytes.fromhex(label),'little') for label,kind in reversed(record.groups) if kind==6);cell=cells[parent];x,y=struct.unpack('<ii',dict(cell.subs())[b'XCLC'][:8]);grids[(x,y)]=decode_heights(dict(record.subs())[b'VHGT'])
                block=next(label for label,kind in record.groups if kind==4);subblock=next(label for label,kind in record.groups if kind==5)
                self.assertEqual(struct.unpack('<hh',bytes.fromhex(block)),(y//32,x//32));self.assertEqual(struct.unpack('<hh',bytes.fromhex(subblock)),(y//8,x//8))
            self.assertEqual([r[-1] for r in grids[(-33,35)]],[r[0] for r in grids[(-32,35)]])
            self.assertEqual(hashlib.sha256(image.read_bytes()).hexdigest(),image_hash);self.assertEqual(hashlib.sha256(native.read_bytes()).hexdigest(),project_hash)
            proof['heightmap']={'cells':2,'land_records':2,'world_no_landscape':False,'seams_match':True,'source_unchanged':True}
            mesh=work/'mesh.json';mesh.write_text(json.dumps({'id':asset['id'],'terrain_mode':'mesh','units_per_meter':70}))
            with patch.object(worldspace,'ROOT',work):plan=worldspace.create(mesh,manifest)
            parsed=list(records(plan['plugin']));world=next(r for r in parsed if r.signature==b'WRLD');self.assertTrue(dict(world.subs())[b'DATA'][0]&0x10)
            self.assertEqual(sum(r.signature==b'CELL' and bool(r.flags&0x400) for r in parsed),1)
            self.assertFalse(any(r.signature==b'LAND' for r in parsed));self.assertEqual(sum(r.signature==b'STAT' for r in parsed),len(asset['sections']));self.assertEqual(sum(r.signature==b'REFR' for r in parsed),len(asset['sections']))
            for record in parsed:
                if record.signature==b'STAT':self.assertFalse(dict(record.subs())[b'MODL'].lower().startswith(b'meshes\\'))
            proof['mesh']={'sections':len(asset['sections']),'world_no_landscape':True,'land_records':0,'static_and_reference_counts_match':True}
        self.assertTrue(all(hashlib.sha256(Path(path).read_bytes()).hexdigest()==sha for path,sha in input_hashes.items()))
        out=ROOT/'test-output/worldspace-test.json';out.parent.mkdir(exist_ok=True);out.write_text(json.dumps(proof,indent=2))

if __name__=='__main__':unittest.main()
