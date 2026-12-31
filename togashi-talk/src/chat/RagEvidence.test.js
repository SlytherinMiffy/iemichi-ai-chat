import { render, screen } from '@testing-library/react';
import RagEvidence from './RagEvidence';

const show = (output, props) => <RagEvidence result={{ seconds: 1, output }} {...props} />;

test('citations render as text and unsafe source links are not clickable', () => {
  render(show({ mode: 'rag', sources: [{ id: 'a', title: '資料', url: 'javascript:alert(1)', quotes: ['<img src=x onerror=alert(1)>'] }] }));
  expect(screen.getByText('<img src=x onerror=alert(1)>')).toBeInTheDocument();
  expect(screen.queryByRole('link')).not.toBeInTheDocument();
});

test('answers from the model are told apart from answers with sources and from chat', () => {
  const label = /AI（Sarashina）の知識による回答/;
  const { rerender } = render(show({ mode: 'general', answer_kind: 'knowledge', sources: [] }));
  expect(screen.getByText(label)).toBeInTheDocument();
  rerender(show({ mode: 'rag', answer_kind: 'source_excerpt', sources: [{ id: 'a', title: '資料' }] }));
  expect(screen.queryByText(label)).not.toBeInTheDocument();
  rerender(show({ mode: 'general', voice: 'chat', sources: [] }));
  expect(screen.queryByLabelText('回答の出典')).not.toBeInTheDocument();
});

test('answers looked up on the web show the pages they used and are not called books or records', () => {
  render(show({ mode: 'general', answer_kind: 'web', sources: [
    { id: 'web-1', title: '空はなぜ青いの？', page: 'kids.gakken.co.jp', url: 'https://kids.gakken.co.jp/a' },
    { id: 'web-2', title: 'あやしいページ', page: 'example.com', url: 'javascript:alert(1)' }
  ] }));
  expect(screen.getByText('ネットで調べた回答（まちがうこともあります）')).toBeInTheDocument();
  expect(screen.getByText('参考にしたページを見る（2件）')).toBeInTheDocument();
  expect(screen.getByText('kids.gakken.co.jp、example.com')).toBeInTheDocument();
  expect(screen.getByText('空はなぜ青いの？ ／ kids.gakken.co.jp')).toBeInTheDocument();
  expect(screen.getAllByRole('link', { hidden: true }).map((link) => [link.textContent, link.href, link.rel]))
    .toEqual([['ページを開く', 'https://kids.gakken.co.jp/a', 'noopener noreferrer']]);
  expect(screen.queryByText(/本や資料|知識による/)).not.toBeInTheDocument();
});

test('the titles of the sources are listed once each, before they are opened', () => {
  const page = (id, title) => ({ id, title, page: id, quotes: ['引用'] });
  render(show({ mode: 'rag', sources: [page('1', '野々市町史'), page('2', '野々市町史'), page('3', '富樫物語')] }));
  expect(screen.getByText('調べた本や資料を見る（3件）')).toBeInTheDocument();
  expect(screen.getByText('野々市町史、富樫物語')).toBeInTheDocument();
});

test('the place of the original image is shown only for checking', () => {
  const sources = [{ id: 'a', title: '資料', image_path: 'scans/a.png' }];
  const { rerender } = render(show({ mode: 'rag', sources }));
  expect(screen.queryByText('scans/a.png')).not.toBeInTheDocument();
  rerender(show({ mode: 'rag', sources }, { detailed: true }));
  expect(screen.getByText('scans/a.png')).toBeInTheDocument();
});

test('weather metadata is displayed separately from historical citations', () => {
  render(show({ mode: 'weather', weather_data: { data_type: '気象モデルの推定', fetched_at: '2026-11-13T12:00:00+09:00' }, sources: [] }));
  expect(screen.getByText(/気象モデルの推定/)).toBeInTheDocument();
  expect(screen.getByText(/外部の天気情報/)).toBeInTheDocument();
});
