// 模拟“你的 Next.js 服务”：后端会话里跑 Agent 循环，最后返回结果
//
// POST /api/chat   { "message": "订单 A001 现在是什么状态？", "session_id": "可选" }
// 返回             { "session_id", "answer", "steps": [{ "type", "name", "ms" }], "total_ms" }
//
// steps 是每一步（切片）的耗时。真实服务如果也返回它，Inspect 就能看到每一步慢在哪里。

export const runtime = "nodejs";
export const dynamic = "force-dynamic";

const OLLAMA_URL = process.env.OLLAMA_URL ?? "http://localhost:11434/v1/chat/completions";
const MODEL = process.env.MODEL ?? "gemma4:e2b-it-qat";
const THINK = process.env.THINK === "on"; // 默认关闭模型的思考，回答更快
const MAX_TURNS = 6;

const SYSTEM = "你是订单客服。必须用工具查询，不要猜测。用中文简短回答。";

// 模拟的业务数据和工具
const ORDERS = {
  A001: { 商品: "键盘", 数量: 2, 状态: "已发货" },
  A002: { 商品: "显示器", 数量: 3, 状态: "待付款" },
  A003: { 商品: "鼠标", 数量: 5, 状态: "已签收" },
  A004: { 商品: "耳机", 数量: 1, 状态: "已取消" },
};
const PRICES = { 键盘: 299, 显示器: 1480, 鼠标: 89, 耳机: 459 };

const TOOLS = {
  get_order: ({ order_id }) => JSON.stringify(ORDERS[order_id] ?? `订单 ${order_id} 不存在`),
  get_price: ({ product }) => String(PRICES[product] ?? `商品 ${product} 不存在`),
};

const TOOL_SPECS = [
  {
    type: "function",
    function: {
      name: "get_order",
      description: "查询订单的商品、数量和状态。",
      parameters: {
        type: "object",
        properties: { order_id: { type: "string", description: "订单号，例如 A001" } },
        required: ["order_id"],
      },
    },
  },
  {
    type: "function",
    function: {
      name: "get_price",
      description: "查询商品的单价（元）。",
      parameters: {
        type: "object",
        properties: { product: { type: "string", description: "商品名，例如 键盘" } },
        required: ["product"],
      },
    },
  },
];

// 后端会话：session_id -> 对话历史（只存在内存里，重启即清空）
const sessions = new Map();

async function callModel(messages) {
  const body = { model: MODEL, messages, tools: TOOL_SPECS };
  if (!THINK) body.reasoning_effort = "none";
  const res = await fetch(OLLAMA_URL, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(`模型服务返回 ${res.status}: ${await res.text()}`);
  return (await res.json()).choices[0].message;
}

export async function POST(request) {
  const started = Date.now();
  const { message, session_id } = await request.json();
  const id = session_id ?? crypto.randomUUID();
  const messages = sessions.get(id) ?? [{ role: "system", content: SYSTEM }];
  messages.push({ role: "user", content: message });

  const steps = [];
  let answer = null;

  try {
    for (let turn = 0; turn < MAX_TURNS && answer === null; turn++) {
      const t0 = Date.now();
      const reply = await callModel(messages);
      steps.push({ type: "llm", name: `turn-${turn + 1}`, ms: Date.now() - t0 });
      messages.push({ role: "assistant", content: reply.content ?? "", tool_calls: reply.tool_calls });

      if (!reply.tool_calls?.length) {
        answer = reply.content ?? "";
        break;
      }
      for (const call of reply.tool_calls) {
        const t1 = Date.now();
        const fn = TOOLS[call.function.name];
        let args = {};
        try {
          args = JSON.parse(call.function.arguments || "{}");
        } catch {}
        const result = fn ? fn(args) : `没有工具 ${call.function.name}`;
        steps.push({ type: "tool", name: call.function.name, ms: Date.now() - t1 });
        messages.push({ role: "tool", tool_call_id: call.id, content: result });
      }
    }
  } catch (error) {
    return Response.json(
      { session_id: id, error: String(error), steps, total_ms: Date.now() - started },
      { status: 502 },
    );
  }

  sessions.set(id, messages);
  return Response.json({
    session_id: id,
    answer: answer ?? "（超过最大轮数，没有得出答案）",
    steps,
    total_ms: Date.now() - started,
  });
}
