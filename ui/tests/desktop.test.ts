// 验证桌面桥检测、无桥降级、路径拼接、收件箱通知文案与后台判断。
import assert from 'node:assert/strict';
import { test } from 'node:test';

function fullApi(overrides: Record<string, unknown> = {}) {
  return {
    select_directory: async (_initial?: string) => '/picked',
    open_in_explorer: async (_path: string) => true,
    notify: async (_title: string, _body: string) => undefined,
    get_autostart: async () => false,
    set_autostart: async (_enabled: boolean) => false,
    ...overrides,
  };
}

async function loadDesktop() {
  return import(`../src/desktop.ts?test=${crypto.randomUUID()}`);
}

function fakeWindow(initial?: unknown) {
  const target = new EventTarget();
  Object.defineProperty(target, 'pywebview', {
    configurable: true,
    writable: true,
    value: initial,
  });
  return target as EventTarget & { pywebview?: unknown };
}

function installGlobals(values: Record<string, unknown>) {
  for (const [name, value] of Object.entries(values)) {
    Object.defineProperty(globalThis, name, { configurable: true, value });
  }
}

function removeGlobals(...names: string[]) {
  for (const name of names) Reflect.deleteProperty(globalThis, name);
}

test('bridgeFrom 识别完整桥对象并拒绝缺失或非对象的结构', async () => {
  const { bridgeFrom } = await loadDesktop();
  const api = fullApi();
  assert.equal(bridgeFrom({ pywebview: { api } }), api);
  assert.equal(bridgeFrom(null), null);
  assert.equal(bridgeFrom(undefined), null);
  assert.equal(bridgeFrom('window'), null);
  assert.equal(bridgeFrom({}), null);
  assert.equal(bridgeFrom({ pywebview: null }), null);
  assert.equal(bridgeFrom({ pywebview: 'api' }), null);
  assert.equal(bridgeFrom({ pywebview: {} }), null);
  assert.equal(bridgeFrom({ pywebview: { api: {} } }), null);
  assert.equal(bridgeFrom({ pywebview: { api: fullApi({ notify: undefined }) } }), null);
  assert.equal(bridgeFrom({ pywebview: { api: fullApi({ set_autostart: 'x' }) } }), null);
});

test('artifactDirectory 取产物父目录并统一用斜杠拼接', async () => {
  const { artifactDirectory } = await loadDesktop();
  assert.equal(
    artifactDirectory('/data/root', 'runs/r/artifacts/n/a.md'),
    '/data/root/runs/r/artifacts/n',
  );
  assert.equal(
    artifactDirectory('/data/root/', 'runs/r/artifacts/n/a.md'),
    '/data/root/runs/r/artifacts/n',
  );
  assert.equal(artifactDirectory('C:\\data\\root\\', 'runs/r/x.md'), 'C:\\data\\root/runs/r');
  assert.equal(artifactDirectory('/data/root', 'a.md'), '/data/root');
  assert.equal(artifactDirectory('/data/root/', 'runs/r/x.md'), '/data/root/runs/r');
  assert.equal(artifactDirectory('/data/root', '/runs/x.md'), '/data/root/runs');
  assert.equal(artifactDirectory('/data/root/', '/runs/r/x.md'), '/data/root/runs/r');
});

test('buildInboxNotice 按类型生成标题并在正文包含工作区、节点与任务', async () => {
  const { buildInboxNotice } = await loadDesktop();
  const base = {
    workspace_name: '演示项目',
    workspace_id: 'ws-1',
    node_name: '编码',
    run_title: '修复登录',
  };
  assert.deepEqual(buildInboxNotice({ ...base, kind: 'request', request_kind: 'permission' }), {
    title: 'AsomForge · 等待授权',
    body: '工作区：演示项目 · 节点：编码 · 任务：修复登录',
  });
  assert.equal(
    buildInboxNotice({ ...base, kind: 'request', request_kind: 'question' }).title,
    'AsomForge · 等待回答',
  );
  assert.equal(
    buildInboxNotice({ ...base, kind: 'request', request_kind: null }).title,
    'AsomForge · 等待回答',
  );
  assert.equal(buildInboxNotice({ ...base, kind: 'review' }).title, 'AsomForge · 待确认');
  assert.equal(buildInboxNotice({ ...base, kind: 'limit' }).title, 'AsomForge · 已达上限');
  assert.equal(buildInboxNotice({ ...base, kind: 'failed' }).title, 'AsomForge · 执行失败');
  assert.equal(buildInboxNotice({ ...base, kind: 'unknown' }).title, 'AsomForge · 待处理');
  assert.equal(
    buildInboxNotice({ ...base, kind: 'review', workspace_name: '' }).body,
    '工作区：ws-1 · 节点：编码 · 任务：修复登录',
  );
  assert.equal(
    buildInboxNotice({ ...base, kind: 'review', workspace_name: undefined }).body,
    '工作区：ws-1 · 节点：编码 · 任务：修复登录',
  );
});

test('detectBackground 按隐藏与聚焦判断，无 document 时 appInBackground 为 false', async () => {
  const { detectBackground, appInBackground } = await loadDesktop();
  assert.equal(detectBackground({ hidden: true, hasFocus: () => true }), true);
  assert.equal(detectBackground({ hidden: false, hasFocus: () => false }), true);
  assert.equal(detectBackground({ hidden: false, hasFocus: () => true }), false);
  assert.equal(appInBackground(), false);
});

test('无 window 时所有桌面能力安全降级', async () => {
  const desktop = await loadDesktop();
  assert.equal(desktop.desktopAvailable(), false);
  assert.equal(await desktop.selectDirectory('/start'), null);
  assert.equal(await desktop.openInExplorer('/data/root'), false);
  assert.equal(await desktop.notify('标题', '正文'), undefined);
  assert.equal(typeof desktop.useDesktopAvailable, 'function');
});

test('浏览器模式 window 无 pywebview 时不显示桌面能力且按 document 状态判断后台', async () => {
  const fake = fakeWindow();
  const document = { hidden: false, hasFocus: () => false };
  installGlobals({ window: fake, document });
  try {
    const desktop = await loadDesktop();
    assert.equal(desktop.desktopAvailable(), false);
    assert.equal(await desktop.selectDirectory('/start'), null);
    assert.equal(await desktop.openInExplorer('/data/root'), false);
    assert.equal(desktop.appInBackground(), true);
    document.hidden = true;
    document.hasFocus = () => true;
    assert.equal(desktop.appInBackground(), true);
    document.hidden = false;
    document.hasFocus = () => true;
    assert.equal(desktop.appInBackground(), false);
  } finally {
    removeGlobals('window', 'document');
  }
});

test('存在桌面桥时初始即检测为可用并转发目录选择、打开与通知', async () => {
  const calls: unknown[][] = [];
  const api = fullApi({
    select_directory: async (initial?: string) => {
      calls.push(['select_directory', initial]);
      return 'D:\\项目';
    },
    open_in_explorer: async (path: string) => {
      calls.push(['open_in_explorer', path]);
      return true;
    },
    notify: async (title: string, body: string) => {
      calls.push(['notify', title, body]);
    },
  });
  installGlobals({ window: fakeWindow({ api }) });
  try {
    const desktop = await loadDesktop();
    assert.equal(desktop.desktopAvailable(), true);
    assert.equal(await desktop.selectDirectory('D:\\项目'), 'D:\\项目');
    await desktop.selectDirectory(undefined);
    assert.deepEqual(calls.slice(0, 2), [
      ['select_directory', 'D:\\项目'],
      ['select_directory', ''],
    ]);
    assert.equal(await desktop.openInExplorer('/data/root'), true);
    assert.deepEqual(calls[2], ['open_in_explorer', '/data/root']);
    await desktop.notify('标题', '正文');
    assert.deepEqual(calls[3], ['notify', '标题', '正文']);
  } finally {
    removeGlobals('window');
  }
});

test('桌面桥调用异常或取消时降级为 null、false 与静默', async () => {
  const api = fullApi({
    select_directory: async () => {
      throw new Error('取消');
    },
    open_in_explorer: async () => {
      throw new Error('拒绝');
    },
    notify: async () => {
      throw new Error('通知失败');
    },
  });
  installGlobals({ window: fakeWindow({ api }) });
  try {
    const desktop = await loadDesktop();
    assert.equal(await desktop.selectDirectory('/start'), null);
    assert.equal(await desktop.openInExplorer('/data/root'), false);
    await desktop.notify('标题', '正文');
  } finally {
    removeGlobals('window');
  }
});

test('目录选择返回空串时归一为 null，打开失败返回 false', async () => {
  const api = fullApi({
    select_directory: async () => '',
    open_in_explorer: async () => 0,
  });
  installGlobals({ window: fakeWindow({ api }) });
  try {
    const desktop = await loadDesktop();
    assert.equal(await desktop.selectDirectory(''), null);
    assert.equal(await desktop.openInExplorer('/data/root'), false);
  } finally {
    removeGlobals('window');
  }
});

test('collectNewInboxIds 首次基线只记录当前项，之后只返回新出现的项', async () => {
  const { collectNewInboxIds } = await loadDesktop();
  const items = [{ id: 'a' }, { id: 'b' }];
  const seen = new Set<string>();
  assert.deepEqual(collectNewInboxIds(seen, items, true), []);
  assert.deepEqual([...seen], ['a', 'b']);
  assert.deepEqual(collectNewInboxIds(seen, items), []);
  assert.deepEqual(collectNewInboxIds(seen, [...items, { id: 'c' }]), [{ id: 'c' }]);
  assert.deepEqual([...seen], ['a', 'b', 'c']);
  assert.deepEqual(collectNewInboxIds(seen, [{ id: 'b' }]), []);
  assert.deepEqual([...seen], ['b']);
});

test('collectNewInboxIds 保留输入顺序且同批重复 id 只返回一次', async () => {
  const { collectNewInboxIds } = await loadDesktop();
  const items = [
    { id: 'c', kind: 'review' },
    { id: 'a', kind: 'review' },
    { id: 'c', kind: 'review' },
    { id: 'b', kind: 'review' },
    { id: 'b', kind: 'review' },
  ];
  const seen = new Set(['a']);
  const fresh = collectNewInboxIds(seen, items);
  assert.deepEqual(
    fresh.map((item) => item.id),
    ['c', 'b'],
  );
  assert.equal(fresh[0].kind, 'review');
  assert.deepEqual([...seen], ['c', 'a', 'b']);
});

test('pywebviewready 事件后刷新可用性并通知订阅者，取消订阅后不再通知', async () => {
  const fake = fakeWindow();
  installGlobals({ window: fake });
  try {
    const desktop = await loadDesktop();
    assert.equal(desktop.desktopAvailable(), false);
    let notifications = 0;
    const unsubscribe = desktop.subscribeDesktop(() => notifications++);
    assert.equal(notifications, 0);
    fake.pywebview = { api: fullApi() };
    fake.dispatchEvent(new Event('pywebviewready'));
    assert.equal(desktop.desktopAvailable(), true);
    assert.equal(notifications, 1);
    fake.dispatchEvent(new Event('pywebviewready'));
    assert.equal(notifications, 1);
    unsubscribe();
    fake.pywebview = undefined;
    fake.dispatchEvent(new Event('pywebviewready'));
    assert.equal(desktop.desktopAvailable(), false);
    assert.equal(notifications, 1);
  } finally {
    removeGlobals('window');
  }
});

test('桥晚于模块加载出现时，新订阅者立即得到最新可用性', async () => {
  const fake = fakeWindow();
  installGlobals({ window: fake });
  try {
    const desktop = await loadDesktop();
    fake.pywebview = { api: fullApi() };
    assert.equal(desktop.desktopAvailable(), false);
    let notifications = 0;
    const unsubscribe = desktop.subscribeDesktop(() => notifications++);
    assert.equal(desktop.desktopAvailable(), true);
    assert.equal(notifications, 1);
    unsubscribe();
  } finally {
    removeGlobals('window');
  }
});
