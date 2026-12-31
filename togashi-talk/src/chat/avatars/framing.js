// 2.5D版と3D版を同じ大きさ・位置で見せるための構図。長さは「頭頂から足元まで」を1とし、頭頂から下へ測る。

// チャットの画面に映す範囲。zoom は拡大率の目盛り、span は映す縦の長さ、width は左右に必ず収める幅、foot は画面の下端の位置。
const WHOLE = { zoom: 0, span: 1.1, width: 0.64, foot: 1.045 };
const UPPER = { zoom: 50, span: 0.46, width: 0.38, foot: 0.414 };
const FACE = { zoom: 100, span: 0.28, width: 0.2, foot: 0.263 };
export const ZOOM = { whole: WHOLE.zoom, upper: UPPER.zoom, face: FACE.zoom };

// 縦長の画面では、幅に合わせると縦が余る。余りは頭の上と下端に3対2で分ける。
function fit({ zoom, span, width, foot }, aspect) {
  const tall = Math.max(span, width / aspect);
  return { zoom, span: tall, foot: foot + 0.4 * (tall - span) };
}

export function bodyFrame(width, height, { framing, zoom }) {
  const aspect = width / height;
  if (framing === 'welcome') {
    // 縦長の画面でも肩当てが左右に収まる幅を確保し、左上のアプリ名に頭が重ならない高さまで下げる。
    return { span: Math.max(0.78, 0.54 / aspect), headroom: Math.max(0.1, 54 / height) };
  }
  const [from, to] = (zoom < UPPER.zoom ? [WHOLE, UPPER] : [UPPER, FACE]).map(shot => fit(shot, aspect));
  const span = from.span * (to.span / from.span) ** ((zoom - from.zoom) / (to.zoom - from.zoom));
  // 下端は span に比例して動かす。画面の1点を中心に、まっすぐ近づくように見える。
  const foot = from.foot + (to.foot - from.foot) * (span - from.span) / (to.span - from.span);
  return { span, headroom: 1 - foot / span };
}

// 静止画（public/avatars/standing-*.webp）を描いたときの構図。headroom は画像の高さを1とする。
export const POSTER = { span: 1.05, headroom: 0.02 };

export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

// 家通が向ける範囲に収めた向き。何周していても、向けない角度はいちばん近い端で止める。
export function facing({ yaw, pitch }, reach) {
  return {
    yaw: reach.yaw === Infinity ? yaw : clamp(yaw - 360 * Math.round(yaw / 360), -reach.yaw, reach.yaw),
    pitch: clamp(pitch, reach.low, reach.high),
  };
}

export function approach(current, target, dt, speed = 6) {
  return current + (target - current) * (1 - Math.exp(-speed * dt));
}
