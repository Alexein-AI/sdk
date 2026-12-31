import {
  type AgentOutputItem,
  type Model,
  type ModelRequest,
  type ModelResponse,
  type StreamEvent,
  Usage,
} from "@openai/agents";

export class Scripted implements Model {
  readonly calls: ModelRequest[] = [];
  constructor(
    private readonly steps: AgentOutputItem[][],
    private readonly withIds = true,
  ) {}

  async getResponse(request: ModelRequest): Promise<ModelResponse> {
    this.calls.push(request);
    const output = this.steps.shift();
    if (!output) throw new Error("the script has no step left");
    const responseId = this.withIds ? `resp-${this.calls.length}` : undefined;
    return { usage: new Usage(), output, responseId };
  }

  async *getStreamedResponse(request: ModelRequest): AsyncIterable<StreamEvent> {
    const { output, responseId } = await this.getResponse(request);
    const usage = { inputTokens: 0, outputTokens: 0, totalTokens: 0 };
    const id = responseId ?? "";
    yield { type: "response_done", response: { id, usage, output } } as StreamEvent;
  }
}

export function says(text: string): AgentOutputItem {
  return {
    type: "message",
    role: "assistant",
    status: "completed",
    content: [{ type: "output_text", text }],
  };
}

export function calls(name: string, args: Record<string, unknown>, callId: string) {
  return {
    type: "function_call",
    callId,
    name,
    arguments: JSON.stringify(args),
    status: "completed",
  } as AgentOutputItem;
}
