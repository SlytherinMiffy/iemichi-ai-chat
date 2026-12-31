import { addBond, bondLevel } from './bond';

test('the level rises at each threshold and stops at the last one', () => {
  expect(bondLevel(0)).toMatchObject({ level: 1, title: '初対面', gained: 0, needed: 30 });
  expect(bondLevel(29)).toMatchObject({ level: 1, gained: 29, needed: 30 });
  expect(bondLevel(30)).toMatchObject({ level: 2, title: '親しい知己', gained: 0, needed: 50 });
  expect(bondLevel(2099)).toMatchObject({ level: 9, gained: 599, needed: 600 });
  expect(bondLevel(3000)).toMatchObject({ level: 10, title: '永遠の絆（極）', gained: 900, needed: 900 });
  expect(bondLevel(-5)).toMatchObject({ level: 1, gained: 0 });
});

test('the total never goes past the end of the last level', () => {
  expect(addBond(10, 8)).toBe(18);
  expect(addBond(2995, 35)).toBe(3000);
});
