/* eslint-disable no-restricted-globals */
// 3Dモデルのデータを元に戻す計算を、画面とは別のスレッドで行う。
import { unpackModel } from './packedModel';

self.onmessage = ({ data }) => {
  const views = unpackModel(data);
  self.postMessage(views, views.filter(Boolean));
};
