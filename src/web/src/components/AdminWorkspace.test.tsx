import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { AdminWorkspace, sha256File } from "./AdminWorkspace";

function setupNameRequests(failFirstPatch = false, holdPatch = false, sharedJournal = false) {
  let journalName = "原期刊";
  let unitName = "原编辑部";
  let listCount = 0;
  let patchCount = 0;
  let releasePatch: (() => void) | undefined;
  const requests: { path: string; method: string; body: string | undefined }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const path = String(input);
    const method = init?.method ?? "GET";
    requests.push({ path, method, body: init?.body?.toString() });
    if (method === "PATCH") {
      patchCount += 1;
      if (holdPatch) await new Promise<void>((resolve) => { releasePatch = resolve; });
      if (failFirstPatch && patchCount === 1) {
        return { ok: false, status: 409, text: async () => JSON.stringify({ detail: "名称冲突" }) };
      }
      const name = (JSON.parse(init?.body?.toString() ?? "{}") as { name: string }).name;
      if (path.includes("/journals/")) journalName = name;
      else unitName = name;
      return { ok: true, status: 200, json: async () => ({ id: "updated", name }) };
    }
    if (path === "/api/editorial/units") listCount += 1;
    const items = path === "/api/editorial/units" ? [{
      id: "unit-1", journal_id: "journal-1", journal_name: journalName,
      code: "editorial", name: unitName, policy_key: "law-v1",
      policy_version: "1.0", rollout_state: "shadow",
    }] : [];
    if (sharedJournal && items.length) {
      items.push({ ...items[0], id: "unit-2", code: "second", name: "另一编辑部" });
    }
    return { ok: true, status: 200, json: async () => ({ items }) };
  });
  vi.stubGlobal("fetch", fetchMock);
  return { requests, getListCount: () => listCount, releasePatch: () => releasePatch?.() };
}

async function openUnits() {
  render(<AdminWorkspace />);
  fireEvent.click(screen.getByRole("button", { name: "期刊与编辑单元" }));
  await screen.findByText("原期刊 · 原编辑部");
}

describe("sha256File", () => {
  it("在浏览器本地计算样本清单摘要", async () => {
    const bytes = new TextEncoder().encode("abc");
    const file = {
      arrayBuffer: async () => bytes.buffer,
    } as File;

    await expect(sha256File(file)).resolves.toBe(
      "ba7816bf8f01cfea414140de5dae2223" +
        "b00361a396177a9cb410ff61f20015ad"
    );
  });
});

describe("管理员修改名称", () => {
  it("同刊多个单元只在点击行展开表单，保存后所有行同步刊名", async () => {
    const api = setupNameRequests(false, false, true);
    await openUnits();
    fireEvent.click(screen.getAllByRole("button", { name: "修改期刊名称" })[1]);
    expect(screen.getAllByRole("textbox", { name: "新期刊名称" })).toHaveLength(1);
    fireEvent.change(screen.getByRole("textbox", { name: "新期刊名称" }), { target: { value: "共同新刊名" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByText("共同新刊名 · 原编辑部");
    expect(screen.getByText("共同新刊名 · 另一编辑部")).toBeInTheDocument();
    expect(api.requests.filter((request) => request.method === "PATCH")).toHaveLength(1);
  });

  it("分别保存期刊和编辑部名称，仅发送 name，并刷新列表", async () => {
    const api = setupNameRequests();
    await openUnits();
    fireEvent.click(screen.getByRole("button", { name: "修改期刊名称" }));
    fireEvent.change(screen.getByRole("textbox", { name: "新期刊名称" }), { target: { value: "  新期刊  " } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByText("新期刊 · 原编辑部");
    fireEvent.click(screen.getByRole("button", { name: "修改编辑部名称" }));
    fireEvent.change(screen.getByRole("textbox", { name: "新编辑部名称" }), { target: { value: "新编辑部" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByText("新期刊 · 新编辑部");
    expect(api.requests.filter((request) => request.method === "PATCH")).toEqual([
      { path: "/api/admin/editorial/journals/journal-1", method: "PATCH", body: '{"name":"新期刊"}' },
      { path: "/api/admin/editorial/units/unit-1", method: "PATCH", body: '{"name":"新编辑部"}' },
    ]);
    expect(api.getListCount()).toBe(3);
  });

  it("取消编辑不发送请求", async () => {
    const api = setupNameRequests();
    await openUnits();
    fireEvent.click(screen.getByRole("button", { name: "修改期刊名称" }));
    fireEvent.change(screen.getByRole("textbox", { name: "新期刊名称" }), { target: { value: "未保存" } });
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(screen.getByText("原期刊 · 原编辑部")).toBeInTheDocument();
    expect(api.requests.some((request) => request.method === "PATCH")).toBe(false);
  });

  it("失败后保留输入和错误提示，可重试成功", async () => {
    const api = setupNameRequests(true);
    await openUnits();
    fireEvent.click(screen.getByRole("button", { name: "修改编辑部名称" }));
    fireEvent.change(screen.getByRole("textbox", { name: "新编辑部名称" }), { target: { value: "重试名称" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("名称冲突");
    expect(screen.getByRole("textbox", { name: "新编辑部名称" })).toHaveValue("重试名称");
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await screen.findByText("原期刊 · 重试名称");
    await waitFor(() => expect(api.getListCount()).toBe(2));
  });

  it("提交中禁止重复保存，成功后更新其他视图的单元选择器", async () => {
    const api = setupNameRequests(false, true);
    await openUnits();
    fireEvent.click(screen.getByRole("button", { name: "修改编辑部名称" }));
    fireEvent.change(screen.getByRole("textbox", { name: "新编辑部名称" }), { target: { value: "当前编辑部" } });
    fireEvent.click(screen.getByRole("button", { name: "保存" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "提交中…" })).toBeDisabled());
    expect(screen.getByRole("button", { name: "取消" })).toBeDisabled();
    expect(api.requests.filter((request) => request.method === "PATCH")).toHaveLength(1);
    api.releasePatch();
    await screen.findByText("原期刊 · 当前编辑部");
    fireEvent.click(screen.getByRole("button", { name: "启用验证" }));
    expect(screen.getByRole("option", { name: "当前编辑部" })).toBeInTheDocument();
  });
});
