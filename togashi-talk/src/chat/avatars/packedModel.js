// scripts/pack-model.cjs で詰めた3Dモデルのデータを元に戻す。詰めていないモデルもそのまま読める。
const NAME = 'TOGASHI_packed';

function unpack(bytes, { count, width, step, grid }) {
  const values = new ({ 1: Uint8Array, 2: grid ? Int16Array : Uint16Array, 4: grid ? Int32Array : Uint32Array }[width])(count);
  for (let plane = 0; plane < width; plane++) {
    const start = plane * count;
    const shift = 8 * plane;
    for (let i = 0; i < count; i++) values[i] |= bytes[start + i] << shift;
  }
  for (let i = step; i < count; i++) values[i] += values[i - step];
  if (!grid) return values.buffer;
  const decimals = new Float32Array(count);
  for (let i = 0; i < count; i++) decimals[i] = values[i] / grid;
  return decimals.buffer;
}

// モデル全体のデータを元に戻す。返す並びの番号は bufferViews の番号で、詰めていないものは空にする。
export function unpackModel(file) {
  const length = new DataView(file).getUint32(12, true);
  const { bufferViews } = JSON.parse(new TextDecoder().decode(new Uint8Array(file, 20, length)));
  return bufferViews.map(({ byteOffset = 0, extensions }) => extensions?.[NAME]
    && unpack(new Uint8Array(file, 28 + length + byteOffset), extensions[NAME]));
}

// GLTFLoader用の拡張。views には、先に unpackModel で戻しておいたものを渡せる。
export default class PackedModel {
  name = NAME;

  constructor(parser, views) { this.parser = parser; this.views = views; }

  loadBufferView(index) {
    const { buffer, byteOffset = 0, extensions } = this.parser.json.bufferViews[index];
    if (!extensions?.[NAME]) return null; // 対象外のデータはGLTFLoaderに任せる。
    if (this.views) return Promise.resolve(this.views[index]);
    return this.parser.getDependency('buffer', buffer).then(data => unpack(new Uint8Array(data, byteOffset), extensions[NAME]));
  }
}
