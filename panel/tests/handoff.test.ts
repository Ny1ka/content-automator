import { mkdtempSync, rmSync, utimesSync, writeFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { afterEach, beforeEach, expect, it } from 'vitest';

interface Handoff {
  answered: (file: string, since: number) => boolean;
  waitForAnswer: (file: string, since: number, ms?: number, every?: number) => Promise<boolean>;
}
const { answered, waitForAnswer } = createRequire(import.meta.url)('../plugin/handoff.js') as Handoff;

let dir: string;
let file: string;
beforeEach(() => {
  dir = mkdtempSync(join(tmpdir(), 'ca-handoff-'));
  file = join(dir, 'shell.json');
});
afterEach(() => rmSync(dir, { recursive: true, force: true }));

const write = (pid: number, at: number) => {
  writeFileSync(file, JSON.stringify({ pid }));
  utimesSync(file, at / 1000, at / 1000);
};

it('believes only an answer that is newer than the question, from an app that is running', () => {
  const asked = Date.now();
  expect(answered(file, asked)).toBe(false);
  write(process.pid, asked - 60_000); // left behind, and its number belongs to another program now
  expect(answered(file, asked)).toBe(false);
  write(process.pid, asked + 10);
  expect(answered(file, asked)).toBe(true);
  write(99_999_999, asked + 10);
  expect(answered(file, asked)).toBe(false);
  writeFileSync(file, '{');
  expect(answered(file, asked - 1000)).toBe(false);
});

it('gives up after a while, and hears an answer that comes late', async () => {
  const asked = Date.now();
  expect(await waitForAnswer(file, asked, 30, 5)).toBe(false);
  const late = waitForAnswer(file, asked, Infinity, 5);
  write(process.pid, asked + 50);
  expect(await late).toBe(true);
});
