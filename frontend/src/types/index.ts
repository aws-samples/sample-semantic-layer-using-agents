// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

// Type definitions for the Semantic Layer application

export interface Product {
  product_id: number;
  product_name: string;
  supplier_id?: number;
  category_id?: number;
  quantity_per_unit?: string;
  unit_price?: number;
  units_in_stock?: number;
  units_on_order?: number;
  reorder_level?: number;
  discontinued: boolean;
}

export interface Customer {
  customer_id: string;
  company_name: string;
  contact_name?: string;
  contact_title?: string;
  address?: string;
  city?: string;
  region?: string;
  postal_code?: string;
  country?: string;
  phone?: string;
  fax?: string;
}

export interface Order {
  order_id: number;
  customer_id: string;
  employee_id: number;
  order_date: string;
  required_date?: string;
  shipped_date?: string;
  ship_via?: number;
  freight?: number;
  ship_name?: string;
  ship_address?: string;
  ship_city?: string;
  ship_region?: string;
  ship_postal_code?: string;
  ship_country?: string;
}

export interface Supplier {
  supplier_id: number;
  company_name: string;
  contact_name?: string;
  contact_title?: string;
  address?: string;
  city?: string;
  region?: string;
  postal_code?: string;
  country?: string;
  phone?: string;
  fax?: string;
  homepage?: string;
}

export interface TableInfo {
  table_name: string;
  row_count: number;
  column_count: number;
  columns?: string[];
}

export interface SearchResult {
  id: string;
  type: 'product' | 'document';
  title: string;
  description?: string;
  score: number;
  metadata?: Record<string, any>;
  content?: string;
}

export interface GraphNode {
  id: string;
  label: string;
  type: string;
  properties?: Record<string, any>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  label: string;
  properties?: Record<string, any>;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface QueryResult {
  columns: string[];
  rows: any[][];
  row_count: number;
  execution_time?: number;
}

export interface ApiResponse<T = any> {
  success: boolean;
  data?: T;
  error?: string;
  message?: string;
}

export interface DashboardStats {
  total_products: number;
  total_customers: number;
  total_orders: number;
  total_documents: number;
  recent_activity: RecentActivity[];
}

export interface RecentActivity {
  id: string;
  type: 'query' | 'search' | 'discovery';
  description: string;
  timestamp: string;
}

export interface NaturalLanguageQueryRequest {
  query: string;
  operation?: string;
}

export interface SemanticSearchRequest {
  action: string;
  query: string;
  index_name: string;
  limit?: number;
  similarity_threshold?: number;
}

export interface GraphQueryRequest {
  action: string;
  entity: string;
  depth?: number;
  relationship_type?: string;
}

// Async Orchestration Types
export interface ProgressUpdate {
  timestamp: string;
  message: string;
  tool: string;
  details?: Record<string, any>;
}

export interface ExecutionStatus {
  success: boolean;
  execution_id: string;
  status: 'RUNNING' | 'COMPLETED' | 'FAILED' | 'CANCELLED';
  query: string;
  progress: ProgressUpdate[];
  created_at: string;
  updated_at: string;
  completed_at?: string;
  result?: string;
  error?: string;
  duration_seconds?: number;
  metadata?: {
    progress_count: number;
    last_update: string;
  };
}

export interface StartExecutionRequest {
  query: string;
  callback_url?: string;
}

export interface StartExecutionResponse {
  success: boolean;
  message: string;
  execution_id: string;
  execution_arn: string;
  query: string;
  callback_url?: string;
  status_endpoint: string;
  result_endpoint: string;
  timestamp: string;
}
