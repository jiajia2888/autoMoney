const test=require('node:test'),assert=require('node:assert/strict');
const pb=require('../HxTechPages/assets/photo-batch.js');
const C=n=>Array.from({length:n},(_,i)=>({id:i+1,title:'文'+(i+1)}));
const flat=ps=>ps.map(p=>p.image_id+':'+p.copy_id);
const st=(images,mode='zip')=>({images,mode,custom:new Set()});
test('zip pairs the longer side in order and reuses the shorter side',()=>{
 assert.deepEqual(flat(pb.plan([10,20,30],C(6),'zip',new Set())),['10:1','20:2','30:3','10:4','20:5','30:6']);
 assert.deepEqual(flat(pb.plan([10,20,30],C(3),'zip',new Set())),['10:1','20:2','30:3']);
 assert.deepEqual(flat(pb.plan([10],C(3),'zip',new Set())),['10:1','10:2','10:3']);
 assert.deepEqual(flat(pb.plan([10,20],C(3),'zip',new Set())),['10:1','20:2','10:3']);
 assert.deepEqual(flat(pb.plan([10,20,30],[{id:0,title:'当前'}],'zip',new Set())),['10:0','20:0','30:0']);
});
test('all is the full cross product; empty sides give nothing',()=>{
 assert.equal(pb.plan([10,20,30],C(6),'all',new Set()).length,18);
 assert.equal(pb.plan([],C(3),'all',new Set()).length,0);
});
test('clicking a cell freezes the current plan into custom, then toggles',()=>{
 const s=st([10,20]),copies=C(2);
 pb.toggle(s,copies,10,2);assert.equal(s.mode,'custom');
 assert.deepEqual(flat(pb.plan(s.images,copies,s.mode,s.custom)),['10:1','10:2','20:2']);
 pb.toggleLine(s,copies,{image:10});assert.deepEqual(flat(pb.plan(s.images,copies,s.mode,s.custom)),['20:2']);
 pb.toggleLine(s,copies,{copy:1});assert.deepEqual(flat(pb.plan(s.images,copies,s.mode,s.custom)),['10:1','20:1','20:2']);
 pb.remove(s,20);assert.deepEqual(flat(pb.plan(s.images,copies,s.mode,s.custom)),['10:1']);
});
test('image set caps at six, ignores duplicates and reorders',()=>{
 const s=st([]);for(const id of [1,2,3,4,5,6])pb.add(s,id);
 assert.equal(pb.add(s,3),false);assert.throws(()=>pb.add(s,7));
 pb.move(s,1,1);assert.deepEqual(s.images.slice(0,2),[2,1]);pb.move(s,2,-1);assert.deepEqual(s.images.slice(0,2),[2,1]);
});
test('matrix shows the count and flags oversized batches',()=>{
 const html=pb.matrixHTML(st([1,2,3,4,5,6],'all'),C(6));
 assert.match(html,/<strong>36<\/strong>/);assert.match(html,/超过每批 30 条/);
 assert.doesNotMatch(pb.matrixHTML(st([1,2],'zip'),[{id:1,title:'<b>x'}]),/<b>x/);
});
test('video set mixes local uploads with 超级编导 avatars (sd + asset id)',()=>{
 const s={images:[],kind:'v',mode:'zip',custom:new Set()};
 pb.add(s,'12');pb.add(s,'sd34');assert.deepEqual(s.images,[12,'sd34']);
 assert.equal(pb.add(s,'sd34'),false);assert.equal(pb.isSd('sd34'),true);assert.equal(pb.isSd('sdx'),false);assert.equal(pb.isSd(12),false);
 const html=pb.stripHTML(s);
 assert.match(html,/\/api\/v1\/videos\/12\/media\/poster/);
 assert.match(html,/\/api\/v1\/production\/assets\/34\/cover/);
 assert.match(html,/data-pp-play="\/api\/v1\/production\/assets\/34\/preview"/);
 pb.toggle(s,C(1),pb.id(s,'sd34'),1);assert.deepEqual(flat(pb.plan(s.images,C(1),s.mode,s.custom)),['12:1']);
 pb.remove(s,'sd34');assert.deepEqual(s.images,[12]);
});
