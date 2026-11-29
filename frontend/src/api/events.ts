// 统一读取资源检查、模型测试和平台试运行的服务端事件流。
export async function readEventStream<T>(
  response: Response,
  signal: AbortSignal,
  onEvent: (event: T) => void,
  isTerminal: (event: T) => boolean,
): Promise<void> {
  if (!response.body) throw new Error('服务没有返回事件流');
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let completed = false;

  const consume = (block: string) => {
    const data = block
      .split(/\r?\n/)
      .filter((line) => line.startsWith('data:'))
      .map((line) => line.slice(5).trimStart());
    if (!data.length) return;
    const event = JSON.parse(data.join('\n')) as T;
    if (signal.aborted) return;
    onEvent(event);
    completed ||= isTerminal(event);
  };

  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      let boundary = /\r?\n\r?\n/.exec(buffer);
      while (boundary) {
        consume(buffer.slice(0, boundary.index));
        buffer = buffer.slice(boundary.index + boundary[0].length);
        boundary = /\r?\n\r?\n/.exec(buffer);
      }
      if (done) break;
    }
    if (buffer.trim()) consume(buffer);
    if (!completed && !signal.aborted) throw new Error('事件流已中断，请重试');
  } finally {
    reader.releaseLock();
  }
}
