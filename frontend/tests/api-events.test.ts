// 验证共享事件流读取器对分块、CRLF、结束事件及意外断流的处理。
import test from 'node:test';
import assert from 'node:assert/strict';
import { readEventStream } from '../src/api/events.ts';

test('reads CRLF event data split across chunks and waits for terminal status', async () => {
  const chunks = ['data: {"status":"run', 'ning"}\r\n\r\ndata: {"status":"passed"}\r\n\r\n'];
  const stream = new ReadableStream({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(new TextEncoder().encode(chunk));
      controller.close();
    },
  });
  const events: { status: string }[] = [];

  await readEventStream(
    new Response(stream),
    new AbortController().signal,
    (event) => events.push(event),
    (event) => event.status !== 'running',
  );

  assert.deepEqual(events, [{ status: 'running' }, { status: 'passed' }]);
});

test('reports when a stream ends before the terminal event', async () => {
  const stream = new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode('data: {"status":"running"}\n\n'));
      controller.close();
    },
  });

  await assert.rejects(
    readEventStream(
      new Response(stream),
      new AbortController().signal,
      () => undefined,
      (event: { status: string }) => event.status !== 'running',
    ),
    /中断/,
  );
});
