import { TextDecoder } from 'util';
import PackedModel, { unpackModel } from './packedModel';

const { packModel, roundColor } = require('../../../scripts/pack-model.cjs');

// 位置（float）・色（16bit）・面の番号と、一部の頂点だけを動かす表情（sparse）、同じ時刻を使う2つの動き、画像を持つ小さなGLB。
function glb() {
  const position = new Float32Array([0, 1.5, -2, 0.1, 1.7, -2.25, 0.333333, 0, 0.5]);
  const color = new Uint16Array([0, 65535, 7, 65535, 3, 9, 65535, 65535, 1, 2, 3, 4]);
  const index = new Uint16Array([0, 2, 1, 0]);
  const morphIndex = new Uint16Array([1, 2]);
  const morph = new Float32Array([0.01, 0, 0, 0, -0.02, 0]);
  const time = new Float32Array([0, 1 / 30, 1 / 15]);
  const travel = new Float32Array([0, 0.9, 0, 0, 0.90001, 0, 0, 0.8, 0]);
  const turn = new Float32Array([0, 0, 0, 1, 0, 0.7071068, 0, 0.7071068, 0, 1, 0, 0]);
  const parts = [position, color, index, morphIndex, morph, time, time, travel, turn].map(data => Buffer.from(data.buffer));
  parts.push(Buffer.from('png!'));
  let byteOffset = 0;
  const bufferViews = parts.map(({ length }) => {
    const view = { buffer: 0, byteOffset, byteLength: length };
    byteOffset += length;
    return view;
  });
  const json = Buffer.from(JSON.stringify({
    asset: { version: '2.0' }, bufferViews,
    accessors: [
      { bufferView: 0, componentType: 5126, count: 3, type: 'VEC3', min: [0, 0, -2.25], max: [0.333333, 1.7, 0.5] },
      { bufferView: 1, componentType: 5123, count: 3, type: 'VEC4', normalized: true },
      { bufferView: 2, componentType: 5123, count: 3, type: 'SCALAR' },
      { componentType: 5126, count: 3, type: 'VEC3', sparse: { count: 2, indices: { bufferView: 3, componentType: 5123 }, values: { bufferView: 4 } } },
      { bufferView: 5, componentType: 5126, count: 3, type: 'SCALAR' },
      { bufferView: 6, componentType: 5126, count: 3, type: 'SCALAR' },
      { bufferView: 7, componentType: 5126, count: 3, type: 'VEC3' },
      { bufferView: 8, componentType: 5126, count: 3, type: 'VEC4' },
    ],
    animations: [{
      samplers: [{ input: 4, output: 6 }, { input: 5, output: 7 }],
      channels: [{ sampler: 0, target: { node: 0, path: 'translation' } }, { sampler: 1, target: { node: 0, path: 'rotation' } }],
    }],
    images: [{ bufferView: 9, mimeType: 'image/png' }],
    textures: [{ source: 0, sampler: 0 }],
    meshes: [{ primitives: [{ attributes: { POSITION: 0, COLOR_0: 1 }, indices: 2, targets: [{ POSITION: 3 }] }] }],
  }));
  const text = Buffer.concat([json, Buffer.alloc(-json.length & 3, ' ')]);
  const bin = Buffer.concat(parts);
  const head = Buffer.alloc(20);
  const binHead = Buffer.alloc(8);
  head.write('glTF', 'latin1');
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(28 + text.length + bin.length, 8);
  head.writeUInt32LE(text.length, 12);
  binHead.writeUInt32LE(bin.length, 0);
  return { file: Buffer.concat([head, text, binHead, bin]), position, color, index, morphIndex, morph, time, travel, turn };
}

test('restores the numbers that the pack script rearranged and keeps the images', async () => {
  window.TextDecoder ??= TextDecoder; // jsdomにはない。
  const { file, position, color, index, morphIndex, morph, time, travel, turn } = glb();
  const packed = packModel(file, image => Buffer.from(`webp:${image}`));
  expect(packed.readUInt32LE(8)).toBe(packed.length);
  const length = packed.readUInt32LE(12);
  const json = JSON.parse(packed.toString('utf8', 20, 20 + length));
  expect(json.extensionsRequired).toEqual(['TOGASHI_packed', 'EXT_texture_webp']);
  const buffer = new Uint8Array(packed.subarray(28 + length)).buffer;
  const [vertex, tint, face, face2, still, start, start2, move, spin] = [
    ...json.accessors.slice(0, 3).map(({ bufferView }) => bufferView),
    json.accessors[3].sparse.indices.bufferView, json.accessors[3].sparse.values.bufferView,
    ...json.accessors.slice(4).map(({ bufferView }) => bufferView),
  ];
  // 先にまとめて元に戻しても、読み込むときに1つずつ戻しても、同じ結果になる。
  const views = unpackModel(new Uint8Array(packed).buffer);
  for (const model of [new PackedModel({ json, getDependency: async () => buffer }), new PackedModel({ json }, views)]) {
    const read = async (view, Type, count) => Array.from(new Type(await model.loadBufferView(view), 0, count));
    const near = (actual, expected, limit) => actual.forEach((value, i) => expect(Math.abs(value - expected[i])).toBeLessThanOrEqual(limit));
    near(await read(vertex, Float32Array, 9), position, 0.00004); // 0.04 mm
    near(await read(still, Float32Array, 6), morph, 0.00004);
    near(await read(move, Float32Array, 9), travel, 0.00004);
    near(await read(spin, Float32Array, 12), turn, 0.00004);
    near(await read(tint, Uint16Array, 12), color, 128);
    expect(await read(face, Uint16Array, 3)).toEqual(Array.from(index.subarray(0, 3)));
    expect(await read(face2, Uint16Array, 2)).toEqual(Array.from(morphIndex));
    expect(await read(start, Float32Array, 3)).toEqual(Array.from(time));
  }
  expect(start2).toBe(start); // 同じ中身は1つにまとまる。

  const [image] = json.images;
  const { byteOffset, byteLength } = json.bufferViews[image.bufferView];
  expect(image.mimeType).toBe('image/webp');
  expect(Buffer.from(buffer, byteOffset, byteLength).toString()).toBe('webp:png!');
  expect(json.textures).toEqual([{ sampler: 0, extensions: { EXT_texture_webp: { source: 0 } } }]);
});

test('rounds dark colors finely enough that no bands appear on the screen', () => {
  const shown = value => { const c = value / 65535; return 255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055); };
  for (let value = 0; value < 65536; value += 7) expect(Math.abs(shown(roundColor(value)) - shown(value))).toBeLessThan(0.5);
});

test('leaves an ordinary model to the standard loader', () => {
  const model = new PackedModel({ json: { bufferViews: [{ buffer: 0, byteLength: 4 }] } });
  expect(model.loadBufferView(0)).toBeNull();
});
