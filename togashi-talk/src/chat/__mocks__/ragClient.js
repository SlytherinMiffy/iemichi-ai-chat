// jest.mock('…/ragClient') を書いたテストで使われる。質問はどこにも送らず、返事は各テストで決める。
export const ragClient = { connect: jest.fn(), ask: jest.fn(), wait: jest.fn(), cancel: jest.fn(), reset: jest.fn() };
export const createRagClient = () => ({ ...ragClient });
