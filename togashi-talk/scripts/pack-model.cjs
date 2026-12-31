// 3Dモデル（GLB）を、通信で小さくなる形に直す。
// 1. 画像をWebPにする。
// 2. 頂点や動きの数値を、見分けのつかない細かさに丸めて整数にする。
// 3. 隣との差をバイトごとに並べる。似た値が続くので、サーバーのgzipでよく縮む。
// 元に戻すのは src/chat/avatars/packedModel.js。
const NAME = 'TOGASHI_packed';
const WEBP = 'EXT_texture_webp';
const PARTS = { SCALAR: 1, VEC2: 2, VEC3: 3, VEC4: 4 };
const READ = {
  5121: [1, 'readUInt8'], 5123: [2, 'readUInt16LE'], 5125: [4, 'readUInt32LE'], 5126: [4, 'readFloatLE'],
};
const FLOAT = 5126;
const IMAGE_QUALITY = 92;
// 1をいくつに刻むか。位置は1/16384 m（約0.06 mm）で、会話の画面の1画素の20分の1ほど。
const GRID = {
  POSITION: 16384, NORMAL: 256, TEXCOORD_0: 16384, translation: 65536, rotation: 16384, scale: 16384, weights: 4096,
};

// 色は、暗いほど細かく刻む。どの明るさでも、画面に出る色のずれは256段階の1段階の半分に届かない。
function roundColor(value) {
  const step = 2 ** Math.max(0, Math.floor(Math.log2(0.00668 * 65535 * (Math.max(value, 52) / 65535) ** 0.5833)));
  return Math.min(65535, Math.round(value / step) * step);
}

function packModel(source, toWebp) {
  if (source.toString('latin1', 0, 4) !== 'glTF' || source.readUInt32LE(4) !== 2) throw new Error('GLB形式のモデルではありません。');
  const jsonLength = source.readUInt32LE(12);
  const json = JSON.parse(source.toString('utf8', 20, 20 + jsonLength));
  const bin = source.subarray(28 + jsonLength);

  // 数値の使い道。丸める細かさを決める。
  const roles = new Map();
  for (const { primitives } of json.meshes) {
    for (const { attributes, targets = [] } of primitives) {
      for (const group of [attributes, ...targets]) for (const [role, accessor] of Object.entries(group)) roles.set(accessor, role);
    }
  }
  for (const { channels, samplers } of json.animations ?? []) {
    for (const { sampler, target } of channels) roles.set(samplers[sampler].output, target.path);
  }

  const bufferViews = [];
  const chunks = [];
  const known = new Map(); // 同じ中身は1つにまとめる。
  let size = 0;
  function add(bytes, packed) {
    const key = JSON.stringify(packed ?? null) + bytes.toString('latin1');
    if (!known.has(key)) {
      known.set(key, bufferViews.length);
      bufferViews.push({ buffer: 0, byteOffset: size, byteLength: bytes.length, ...(packed && { extensions: { [NAME]: packed } }) });
      const padded = Buffer.concat([bytes, Buffer.alloc(-bytes.length & 3)]);
      chunks.push(padded);
      size += padded.length;
    }
    return known.get(key);
  }

  function pack({ bufferView, byteOffset = 0, componentType }, count, step, role) {
    const [bytes, method] = READ[componentType];
    const { byteOffset: start = 0, byteStride = bytes * step } = json.bufferViews[bufferView];
    const at = i => start + byteOffset + Math.floor(i / step) * byteStride + i % step * bytes;
    let values = Array.from({ length: count * step }, (_, i) => bin[method](at(i)));
    let width = bytes;
    let grid;
    if (componentType === FLOAT) {
      grid = GRID[role];
      if (grid) {
        values = values.map(value => Math.round(value * grid));
        width = values.every(value => Math.abs(value) < 32768) ? 2 : 4;
      } else values = values.map((_, i) => bin.readUInt32LE(at(i))); // 時刻は丸めず、ビットの並びをそのまま使う。
    } else if (role === 'COLOR_0' && componentType === 5123) values = values.map(roundColor);

    const packed = Buffer.alloc(values.length * width);
    values.forEach((value, i) => {
      const difference = i < step ? value : value - values[i - step];
      for (let plane = 0; plane < width; plane++) packed[plane * values.length + i] = difference >>> (8 * plane);
    });
    return add(packed, { count: values.length, width, step, ...(grid && { grid }) });
  }

  json.accessors.forEach((accessor, index) => {
    const { bufferView, componentType, count, type, sparse } = accessor;
    const step = PARTS[type];
    const role = roles.get(index);
    if (bufferView !== undefined) accessor.bufferView = pack(accessor, count, step, role);
    delete accessor.byteOffset;
    if (sparse) {
      sparse.indices = { bufferView: pack(sparse.indices, sparse.count, 1), componentType: sparse.indices.componentType };
      sparse.values = { bufferView: pack({ ...sparse.values, componentType }, sparse.count, step, role) };
    }
    if (GRID[role]) for (const key of ['min', 'max']) accessor[key] &&= accessor[key].map(value => Math.round(value * GRID[role]) / GRID[role]);
  });
  for (const image of json.images ?? []) {
    const { byteOffset = 0, byteLength } = json.bufferViews[image.bufferView];
    image.bufferView = add(toWebp(bin.subarray(byteOffset, byteOffset + byteLength), IMAGE_QUALITY));
    image.mimeType = 'image/webp';
  }
  for (const texture of json.textures ?? []) {
    texture.extensions = { ...texture.extensions, [WEBP]: { source: texture.source } };
    delete texture.source;
  }
  json.bufferViews = bufferViews;
  json.buffers = [{ byteLength: size }];
  const extensions = [NAME, ...(json.textures?.length ? [WEBP] : [])];
  json.extensionsUsed = [...(json.extensionsUsed ?? []), ...extensions];
  json.extensionsRequired = [...(json.extensionsRequired ?? []), ...extensions];

  const text = Buffer.from(JSON.stringify(json));
  const padded = Buffer.concat([text, Buffer.alloc(-text.length & 3, ' ')]);
  const head = Buffer.alloc(20);
  head.write('glTF', 'latin1');
  head.writeUInt32LE(2, 4);
  head.writeUInt32LE(28 + padded.length + size, 8);
  head.writeUInt32LE(padded.length, 12);
  head.write('JSON', 16, 'latin1');
  const binHead = Buffer.alloc(8);
  binHead.writeUInt32LE(size, 0);
  binHead.write('BIN\0', 4, 'latin1');
  return Buffer.concat([head, padded, binHead, ...chunks]);
}

module.exports = { packModel, roundColor };
