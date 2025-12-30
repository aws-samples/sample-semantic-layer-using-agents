// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import axios, { type AxiosInstance } from 'axios';
import type {
  Product,
  Customer,
  Order,
  Supplier,
  TableInfo,
  SearchResult,
  GraphData,
  QueryResult,
  ApiResponse,
  DashboardStats,
  SemanticSearchRequest,
  GraphQueryRequest,
  StartExecutionRequest,
  StartExecutionResponse,
  ExecutionStatus,
} from '../types';

class ApiService {
  private client: AxiosInstance;
  private baseURL: string;

  constructor() {
    // The API Gateway URL will be passed via environment variable
    // For local development, you can override this
    // In production with nginx proxy, use same origin (empty string or window.location.origin)
    const envBaseUrl = import.meta.env.VITE_API_BASE_URL;
    this.baseURL = envBaseUrl !== undefined && envBaseUrl !== ''
      ? envBaseUrl
      : (typeof window !== 'undefined' ? window.location.origin : 'http://localhost:3000');

    this.client = axios.create({
      baseURL: this.baseURL,
      timeout: 30000,
      headers: {
        'Content-Type': 'application/json',
      },
    });

    // Add response interceptor for error handling and Lambda proxy response parsing
    this.client.interceptors.response.use(
      (response) => {
        // Check if this is a Lambda proxy response (has statusCode and body fields)
        if (response.data && typeof response.data === 'object' &&
            'statusCode' in response.data && 'body' in response.data) {
          // Parse the body field if it's a string
          if (typeof response.data.body === 'string') {
            try {
              response.data = JSON.parse(response.data.body);
            } catch (e) {
              console.error('Failed to parse Lambda proxy response body:', e);
            }
          } else {
            response.data = response.data.body;
          }
        }
        return response;
      },
      (error) => {
        console.error('API Error:', error);
        if (error.response) {
          // Server responded with error status
          throw new Error(error.response.data?.message || error.response.data?.error || 'Server error');
        } else if (error.request) {
          // Request made but no response
          throw new Error('No response from server');
        } else {
          // Error setting up request
          throw new Error(error.message);
        }
      }
    );
  }

  // Data Discovery APIs - use SQL queries through bedrock integration
  async getTables(): Promise<TableInfo[]> {
    const query = "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' ORDER BY table_name";

    const response = await this.client.post<any>('/v3/query', {
      action: 'query_structured_data',
      query: query,
    });

    if (!response.data.success || !response.data.results) {
      return [];
    }

    return response.data.results.map((row: any) => ({
      table_name: row.table_name,
      row_count: 0,
      column_count: 0,
    }));
  }

  async getProducts(limit: number = 100, offset: number = 0): Promise<Product[]> {
    const query = `SELECT product_id, product_name, unit_price, units_in_stock, discontinued, category_id, quantity_per_unit FROM products LIMIT ${limit} OFFSET ${offset}`;

    const response = await this.client.post<any>('/v3/query', {
      action: 'query_structured_data',
      query: query,
    });

    if (!response.data.success || !response.data.results) {
      return [];
    }

    return response.data.results.map((row: any) => ({
      product_id: row.product_id,
      product_name: row.product_name,
      unit_price: parseFloat(row.unit_price) || 0,
      units_in_stock: parseInt(row.units_in_stock) || 0,
      discontinued: row.discontinued === true || row.discontinued === 1 || row.discontinued === '1',
      category_id: row.category_id,
      quantity_per_unit: row.quantity_per_unit,
    }));
  }

  async getCustomers(limit: number = 100, offset: number = 0): Promise<Customer[]> {
    const query = `SELECT customer_id, company_name, contact_name, city, country FROM customers LIMIT ${limit} OFFSET ${offset}`;

    const response = await this.client.post<any>('/v3/query', {
      action: 'query_structured_data',
      query: query,
    });

    if (!response.data.success || !response.data.results) {
      return [];
    }

    return response.data.results.map((row: any) => ({
      customer_id: row.customer_id,
      company_name: row.company_name,
      contact_name: row.contact_name || undefined,
      city: row.city || undefined,
      country: row.country || undefined,
    }));
  }

  async getOrders(limit: number = 100, offset: number = 0): Promise<Order[]> {
    const query = `SELECT order_id, customer_id, employee_id, order_date::text FROM orders LIMIT ${limit} OFFSET ${offset}`;
    const result = await this.executeNaturalLanguageQuery(query);

    return result.rows.map((row: any[]) => ({
      order_id: parseInt(row[0] as string),
      customer_id: row[1] as string,
      employee_id: parseInt(row[2] as string),
      order_date: row[3] as string,
    }));
  }

  async getSuppliers(limit: number = 100, offset: number = 0): Promise<Supplier[]> {
    const query = `SELECT supplier_id, company_name, contact_name, city, country FROM suppliers LIMIT ${limit} OFFSET ${offset}`;
    const result = await this.executeNaturalLanguageQuery(query);

    return result.rows.map((row: any[]) => ({
      supplier_id: parseInt(row[0] as string),
      company_name: row[1] as string,
      contact_name: row[2] as string || undefined,
      city: row[3] as string || undefined,
      country: row[4] as string || undefined,
    }));
  }

  async getTableData(tableName: string, limit: number = 100): Promise<any[]> {
    const query = `SELECT * FROM ${tableName} LIMIT ${limit}`;
    const result = await this.executeNaturalLanguageQuery(query);

    // Return rows as objects with column names
    return result.rows.map((row: any[]) => {
      const obj: any = {};
      result.columns.forEach((col: string, i: number) => {
        obj[col] = row[i];
      });
      return obj;
    });
  }

  // Semantic Search APIs
  async semanticSearch(
    query: string,
    indexName: string = 'products',
    limit: number = 10,
    similarityThreshold: number = 0.5
  ): Promise<SearchResult[]> {
    const payload: SemanticSearchRequest = {
      action: 'semantic_search',
      query,
      index_name: indexName,
      limit,
      similarity_threshold: similarityThreshold,
    };

    const response = await this.client.post<any>(
      '/v3/embeddings',
      payload
    );

    // The API returns results directly in response.data.results
    const apiResults = response.data.results || [];

    // Transform API results to SearchResult format
    return apiResults.map((result: any) => {
      // Agent now returns all fields at top level (schema-agnostic)
      // Build a meaningful title from available fields
      let title = result.product_name || result.title || result.metadata?.product_name || result.metadata?.title;

      if (!title || title.trim() === '') {
        // If no title, construct one from available fields
        if (indexName === 'products') {
          const category = result.category || result.metadata?.category || '';
          const supplier = result.supplier || result.metadata?.supplier || '';
          title = `Product ${result.document_id}${category ? ` - ${category}` : ''}${supplier ? ` (${supplier})` : ''}`;
        } else {
          title = `Document ${result.document_id}`;
        }
      }

      // Extract text from various possible fields
      const text = result.description || result.search_text || result.content || result.text || '';

      // Build metadata object from top-level fields
      const metadata: any = {};

      // For products, collect product-specific fields
      if (indexName === 'products') {
        if (result.product_name) metadata.product_name = result.product_name;
        if (result.category) metadata.category = result.category;
        if (result.supplier) metadata.supplier = result.supplier;
        if (result.unit_price !== undefined) metadata.unit_price = result.unit_price;
        if (result.units_in_stock !== undefined) metadata.units_in_stock = result.units_in_stock;
        if (result.product_id !== undefined) metadata.product_id = result.product_id;
      } else {
        // For documents, collect document-specific fields
        if (result.title) metadata.title = result.title;
        if (result.category) metadata.category = result.category;
        if (result.source_path) metadata.source_path = result.source_path;
        if (result.document_id) metadata.document_id = result.document_id;
      }

      // Also include any metadata that was nested (for backward compatibility)
      if (result.metadata && typeof result.metadata === 'object') {
        Object.assign(metadata, result.metadata);
      }

      return {
        id: result.document_id,
        type: indexName === 'products' ? 'product' : 'document',
        title: title,
        description: text,
        score: result.similarity_score,
        metadata: metadata,
        content: text,
      };
    });
  }

  async setupSearchIndex(indexName: string): Promise<ApiResponse> {
    const response = await this.client.post<ApiResponse>('/v3/embeddings', {
      action: 'setup_index',
      index_name: indexName,
    });
    return response.data;
  }

  // Graph APIs
  async queryGraph(
    entity: string,
    depth: number = 2,
    relationshipType?: string
  ): Promise<GraphData> {
    const payload: GraphQueryRequest = {
      action: 'query_graph',
      entity,
      depth,
    };

    if (relationshipType) {
      payload.relationship_type = relationshipType;
    }

    const response = await this.client.post<any>(
      '/v3/reasoning',
      payload
    );

    // Transform API response to GraphData format
    const apiData = response.data;

    if (!apiData.success || !apiData.entities || !apiData.relationships) {
      return { nodes: [], edges: [] };
    }

    // Create nodes from entities
    const nodes = apiData.entities.map((entityName: string) => ({
      id: entityName,
      label: entityName,
      type: 'entity',
      properties: {}
    }));

    // Create edges from relationships
    const edges = apiData.relationships.map((rel: any, index: number) => ({
      id: `edge-${index}`,
      source: rel.from,
      target: rel.to,
      label: rel.relationship,
      properties: {
        full_path: rel.full_path
      }
    }));

    return { nodes, edges };
  }

  async getEntityNeighbors(entity: string): Promise<GraphData> {
    return this.queryGraph(entity, 1);
  }

  // Natural Language Query APIs
  async executeNaturalLanguageQuery(query: string): Promise<QueryResult> {
    // Use the /v3/query endpoint which returns structured JSON
    // instead of /v3/orchestrate which returns formatted markdown
    const response = await this.client.post<any>('/v3/query', {
      action: 'query_structured_data',
      query: query,
    });

    if (!response.data.success || !response.data.results) {
      return { columns: [], rows: [], row_count: 0 };
    }

    // The /v3/query endpoint returns structured results as an array of objects
    const results = response.data.results;

    if (results.length === 0) {
      return { columns: [], rows: [], row_count: 0 };
    }

    // Extract column names from the first result object
    const columns = Object.keys(results[0]);

    // Convert objects to arrays of values
    const rows = results.map((result: any) =>
      columns.map(col => result[col])
    );

    return {
      columns,
      rows,
      row_count: rows.length,
    };
  }

  async executeBedrockQuery(query: string): Promise<QueryResult> {
    const response = await this.client.post<ApiResponse<QueryResult>>('/v3/query', {
      action: 'text_to_sql',
      query,
    });

    return response.data.data || { columns: [], rows: [], row_count: 0 };
  }

  // Dashboard APIs
  async getDashboardStats(): Promise<DashboardStats> {
    try {
      // Get counts from different endpoints
      const [products, customers] = await Promise.all([
        this.getProducts(1),
        this.getCustomers(1),
      ]);

      return {
        total_products: products.length || 77, // Default from Northwind
        total_customers: customers.length || 91,
        total_orders: 830, // Known from Northwind
        total_documents: 9, // Known from unstructured data
        recent_activity: [],
      };
    } catch (error) {
      console.error('Error fetching dashboard stats:', error);
      return {
        total_products: 0,
        total_customers: 0,
        total_orders: 0,
        total_documents: 0,
        recent_activity: [],
      };
    }
  }

  // Health check
  async healthCheck(): Promise<boolean> {
    try {
      const response = await this.client.post('/v3/orchestrate', {
        operation: 'health_check',
      });
      return response.data.success || false;
    } catch (error) {
      return false;
    }
  }

  // Async Orchestration APIs
  async startAsyncExecution(request: StartExecutionRequest): Promise<StartExecutionResponse> {
    const response = await this.client.post<StartExecutionResponse>(
      '/v3/orchestrate/start',
      request
    );
    return response.data;
  }

  async getExecutionStatus(executionId: string, retries: number = 5): Promise<ExecutionStatus> {
    for (let attempt = 0; attempt < retries; attempt++) {
      try {
        const response = await this.client.get<ExecutionStatus>(
          `/v3/orchestrate/status/${executionId}`
        );
        return response.data;
      } catch (error: any) {
        // Retry on 404 (execution not yet in DynamoDB) or network errors
        if ((error.response?.status === 404 || !error.response) && attempt < retries - 1) {
          const delay = Math.min(1000 * Math.pow(2, attempt), 5000); // Exponential backoff, max 5s
          await new Promise(resolve => setTimeout(resolve, delay));
          continue;
        }
        throw error;
      }
    }
    throw new Error('Execution not found after retries');
  }

  async getExecutionResult(executionId: string): Promise<ExecutionStatus> {
    const response = await this.client.get<ExecutionStatus>(
      `/v3/orchestrate/result/${executionId}`
    );
    return response.data;
  }

  async cancelExecution(executionId: string): Promise<ApiResponse> {
    const response = await this.client.delete<ApiResponse>(
      `/v3/orchestrate/${executionId}`
    );
    return response.data;
  }

  // Poll execution until complete (helper method)
  async pollExecutionUntilComplete(
    executionId: string,
    onProgress?: (status: ExecutionStatus) => void,
    pollInterval: number = 2000,
    maxPolls: number = 150
  ): Promise<ExecutionStatus> {
    let polls = 0;

    while (polls < maxPolls) {
      const status = await this.getExecutionStatus(executionId);

      // Call progress callback if provided
      if (onProgress) {
        onProgress(status);
      }

      // Check if execution is complete
      if (status.status === 'COMPLETED' || status.status === 'FAILED' || status.status === 'CANCELLED') {
        return status;
      }

      // Wait before next poll
      await new Promise(resolve => setTimeout(resolve, pollInterval));
      polls++;
    }

    throw new Error('Execution timed out - exceeded maximum poll attempts');
  }
}

// Export singleton instance
export const apiService = new ApiService();
export default apiService;
