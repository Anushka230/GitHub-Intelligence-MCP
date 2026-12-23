// Types of the backend responses, see docs/api-documentation/backend-api.md

export interface Meta {
  request_id: string;
  total: number | null;
  limit: number | null;
  offset: number | null;
}

export interface ToolExecution {
  tool: string;
  arguments: Record<string, unknown>;
  status: string;
  result_text: string;
  duration_ms: number;
}

export interface AnswerMetadata {
  model: string;
  rounds: number;
  stopped_reason: string;
  prompt_tokens: number;
  completion_tokens: number;
  duration_ms: number;
}

export interface ChatData {
  conversation_id: string;
  message_id: number;
  answer: string;
  tools_used: string[];
  tool_executions: ToolExecution[];
  metadata: AnswerMetadata;
}

export interface ConversationSummary {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface Message {
  id: number;
  role: "user" | "assistant";
  content: string;
  created_at: string;
  tool_executions: ToolExecution[];
  metadata: AnswerMetadata | null;
}

export interface AuthStatus {
  auth_required: boolean;
  authenticated: boolean;
}

export interface DeleteResult {
  deleted: boolean;
  id: string;
}

export interface ConversationDetail extends ConversationSummary {
  messages: Message[];
}

export interface RepositoryRow {
  name: string;
  description: string | null;
  language: string | null;
  stars: number;
  private: boolean;
  fork: boolean;
  archived: boolean;
  updated_at: string;
  url: string;
}

export interface RepositoryDetails {
  name: string;
  description: string | null;
  url: string;
  language: string | null;
  stars: number;
  forks: number;
  open_issues_and_prs: number;
  license: string | null;
  topics: string[];
  default_branch: string;
  created_at: string;
  last_pushed_at: string;
  archived: boolean;
}

export interface IssueCounts {
  repository: string;
  issues_enabled: boolean;
  open: number;
  closed: number;
  total: number;
}

export interface IssueRow {
  number: number;
  title: string;
  state: string;
  url: string;
  author: string | null;
  assignees: string[];
  labels: string[];
  comments: number;
  created_at: string;
  updated_at: string;
  closed_at: string | null;
}

export interface PullRequestRow {
  number: number;
  title: string;
  state: "open" | "merged" | "closed";
  draft: boolean;
  author: string | null;
  head: string;
  base: string;
  labels: string[];
  created_at: string;
  updated_at: string;
  closed_at: string | null;
  merged_at: string | null;
  url: string;
}

export interface CommitRow {
  sha: string;
  message: string;
  author_name: string;
  author_login: string | null;
  date: string;
  url: string;
}

export interface ToolInfo {
  name: string;
  description: string;
  input_schema: {
    type?: string;
    properties?: Record<string, { type?: string; description?: string; default?: unknown; enum?: unknown[]; anyOf?: unknown[] }>;
    required?: string[];
  };
  output_schema: Record<string, unknown> | null;
}

export interface ExecuteResult {
  tool: string;
  is_error: boolean;
  text: string;
  data: unknown;
  duration_ms: number;
}

export interface Health {
  status: "ok" | "down";
  detail?: string | null;
  version?: string | null;
  model?: string;
  tool_count?: number | null;
}

export type IssueState = "open" | "closed" | "all";
