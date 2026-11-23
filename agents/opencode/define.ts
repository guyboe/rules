/**
 * Local shim for `@opencode/plugin`: the OpenCode runtime provides the real
 * module when it loads this plugin. The shim exists so tests and tools can
 * import `plugin.ts` outside the runtime. `Plugin.define` is identity.
 */

export const Plugin = { define: <T>(plugin: T): T => plugin }
