// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useState, useEffect } from 'react';
import {
  Box,
  Paper,
  TextField,
  Button,
  Typography,
  Alert,
  Card,
  CardContent,
  LinearProgress,
  Chip,
  List,
  ListItem,
  ListItemText,
  ListItemIcon,
  Divider,
  IconButton,
  Collapse,
} from '@mui/material';
import {
  PlayArrow as PlayIcon,
  Stop as StopIcon,
  CheckCircle as CheckIcon,
  Error as ErrorIcon,
  Schedule as ScheduleIcon,
  Storage as StorageIcon,
  Search as SearchIcon,
  AccountTree as GraphIcon,
  Psychology as BrainIcon,
  ExpandMore as ExpandIcon,
  ExpandLess as CollapseIcon,
} from '@mui/icons-material';
import ReactMarkdown from 'react-markdown';
import { apiService } from '../../services/api';
import type { ExecutionStatus, ProgressUpdate } from '../../types';

// Example queries for the user
const EXAMPLE_QUERIES = [
  'Find all dairy products from European suppliers and trace their supply chain',
  'Which products mentioned in customer complaints had quality issues?',
  'List the top 5 customers by total order value and their recent orders',
  'Show me the relationship between Queso Cabrales supplier and all its customers',
  'What are the discontinued products and why were they discontinued?',
];

// Map tool names to icons
const TOOL_ICONS: Record<string, React.ReactElement> = {
  system: <BrainIcon fontSize="small" />,
  query_graph: <GraphIcon fontSize="small" />,
  semantic_search: <SearchIcon fontSize="small" />,
  text_to_sql: <StorageIcon fontSize="small" />,
  multi_hop_reasoning: <BrainIcon fontSize="small" />,
  find_shortest_path: <GraphIcon fontSize="small" />,
};

export default function AgentOrchestrator() {
  const [query, setQuery] = useState('');
  const [isExecuting, setIsExecuting] = useState(false);
  const [executionId, setExecutionId] = useState<string | null>(null);
  const [status, setStatus] = useState<ExecutionStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showProgress, setShowProgress] = useState(true);
  const [lastProgressCount, setLastProgressCount] = useState(0);

  // Poll for status updates when execution is running
  useEffect(() => {
    if (!executionId || !isExecuting) return;

    const pollInterval = setInterval(async () => {
      try {
        const executionStatus = await apiService.getExecutionStatus(executionId);
        setStatus(executionStatus);

        // Check if execution is complete
        if (
          executionStatus.status === 'COMPLETED' ||
          executionStatus.status === 'FAILED' ||
          executionStatus.status === 'CANCELLED'
        ) {
          setIsExecuting(false);
          clearInterval(pollInterval);

          // Fetch final result if completed successfully
          if (executionStatus.status === 'COMPLETED') {
            try {
              const finalResult = await apiService.getExecutionResult(executionId);
              setStatus(finalResult);
            } catch (err) {
              console.error('Error fetching final result:', err);
              // Don't show error for final result fetch, we already have the status
            }
          }
        }
      } catch (err) {
        console.error('Error polling status:', err);
        // Don't immediately fail - the retry logic in apiService will handle transient errors
        // Only show error if it persists
      }
    }, 2000);

    return () => clearInterval(pollInterval);
  }, [executionId, isExecuting]);

  // Scroll to latest progress update
  useEffect(() => {
    if (status && status.progress.length > lastProgressCount) {
      setLastProgressCount(status.progress.length);
      // Auto-scroll to bottom of progress list
      const progressList = document.getElementById('progress-list');
      if (progressList) {
        progressList.scrollTop = progressList.scrollHeight;
      }
    }
  }, [status, lastProgressCount]);

  const handleStartExecution = async () => {
    if (!query.trim()) {
      setError('Please enter a query');
      return;
    }

    setIsExecuting(true);
    setError(null);
    setStatus(null);
    setExecutionId(null);
    setLastProgressCount(0);

    try {
      // Start async execution
      const startResponse = await apiService.startAsyncExecution({ query: query.trim() });
      console.log('Execution started:', startResponse);

      // Use execution_id directly from response (already resolved by backend)
      const executionIdFromResponse = startResponse.execution_id;
      setExecutionId(executionIdFromResponse);

      // Set initial loading status immediately
      setStatus({
        execution_id: executionIdFromResponse,
        status: 'RUNNING',
        query: query.trim(),
        progress: [{
          timestamp: new Date().toISOString(),
          message: 'Initializing execution...',
          tool: 'system',
          details: {}
        }],
        created_at: new Date().toISOString(),
        updated_at: new Date().toISOString(),
        success: true
      });

      // Get initial status with retry logic (handled by apiService)
      const initialStatus = await apiService.getExecutionStatus(executionIdFromResponse);
      setStatus(initialStatus);
    } catch (err) {
      console.error('Error starting execution:', err);
      setError(err instanceof Error ? err.message : 'Failed to start execution');
      setIsExecuting(false);
    }
  };

  const handleCancelExecution = async () => {
    if (!executionId) return;

    try {
      await apiService.cancelExecution(executionId);
      setIsExecuting(false);
      setError('Execution cancelled');
    } catch (err) {
      console.error('Error cancelling execution:', err);
      setError(err instanceof Error ? err.message : 'Failed to cancel execution');
    }
  };

  const handleExampleClick = (exampleQuery: string) => {
    setQuery(exampleQuery);
  };

  const getStatusColor = (executionStatus: string) => {
    switch (executionStatus) {
      case 'RUNNING':
        return 'info';
      case 'COMPLETED':
        return 'success';
      case 'FAILED':
        return 'error';
      case 'CANCELLED':
        return 'warning';
      default:
        return 'default';
    }
  };

  const getStatusIcon = (executionStatus: string) => {
    switch (executionStatus) {
      case 'RUNNING':
        return <ScheduleIcon />;
      case 'COMPLETED':
        return <CheckIcon />;
      case 'FAILED':
        return <ErrorIcon />;
      case 'CANCELLED':
        return <StopIcon />;
      default:
        return <ScheduleIcon />;
    }
  };

  return (
    <Box sx={{ maxWidth: 1400, margin: '0 auto' }}>
      <Typography variant="h4" gutterBottom>
        Agent Orchestrator
      </Typography>
      <Typography variant="body1" color="text.secondary" paragraph>
        Run complex semantic layer queries that combine structured data, unstructured documents, and knowledge graph relationships.
        The agent will coordinate between multiple services and provide real-time progress updates.
      </Typography>

      {/* Example Queries */}
      <Paper sx={{ p: 2, mb: 3 }}>
        <Typography variant="h6" gutterBottom>
          Example Queries
        </Typography>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
          {EXAMPLE_QUERIES.map((example, index) => (
            <Chip
              key={index}
              label={example}
              onClick={() => handleExampleClick(example)}
              sx={{ height: 'auto', py: 1, '& .MuiChip-label': { whiteSpace: 'normal' } }}
            />
          ))}
        </Box>
      </Paper>

      {/* Query Input */}
      <Paper sx={{ p: 3, mb: 3 }}>
        <TextField
          fullWidth
          multiline
          rows={4}
          label="Enter your query"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          disabled={isExecuting}
          placeholder="Ask a complex question that requires data from multiple sources..."
          sx={{ mb: 2 }}
        />
        <Box sx={{ display: 'flex', gap: 2 }}>
          <Button
            variant="contained"
            color="primary"
            startIcon={<PlayIcon />}
            onClick={handleStartExecution}
            disabled={isExecuting || !query.trim()}
          >
            Start Execution
          </Button>
          {isExecuting && (
            <Button
              variant="outlined"
              color="error"
              startIcon={<StopIcon />}
              onClick={handleCancelExecution}
            >
              Cancel
            </Button>
          )}
        </Box>
      </Paper>

      {/* Error Display */}
      {error && (
        <Alert severity="error" sx={{ mb: 3 }} onClose={() => setError(null)}>
          {error}
        </Alert>
      )}

      {/* Execution Status */}
      {status && (
        <Box sx={{ mb: 3 }}>
          <Card>
            <CardContent>
              <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', mb: 2 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
                  <Typography variant="h6">Execution Status</Typography>
                  <Chip
                    icon={getStatusIcon(status.status)}
                    label={status.status}
                    color={getStatusColor(status.status) as any}
                    size="small"
                  />
                </Box>
                <Typography variant="caption" color="text.secondary">
                  ID: {executionId}
                </Typography>
              </Box>

              {/* Progress Bar */}
              {isExecuting && <LinearProgress sx={{ mb: 2 }} />}

              {/* Execution Details */}
              <Box sx={{ display: 'flex', gap: 3, mb: 2 }}>
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    Created
                  </Typography>
                  <Typography variant="body2">
                    {new Date(status.created_at).toLocaleString()}
                  </Typography>
                </Box>
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    Last Updated
                  </Typography>
                  <Typography variant="body2">
                    {new Date(status.updated_at).toLocaleString()}
                  </Typography>
                </Box>
                {status.duration_seconds && (
                  <Box>
                    <Typography variant="caption" color="text.secondary">
                      Duration
                    </Typography>
                    <Typography variant="body2">
                      {status.duration_seconds.toFixed(2)}s
                    </Typography>
                  </Box>
                )}
                <Box>
                  <Typography variant="caption" color="text.secondary">
                    Progress Updates
                  </Typography>
                  <Typography variant="body2">
                    {status.progress.length}
                  </Typography>
                </Box>
              </Box>

              <Divider sx={{ my: 2 }} />

              {/* Query Display */}
              <Typography variant="caption" color="text.secondary">
                Query
              </Typography>
              <Typography variant="body2" sx={{ mb: 2, fontStyle: 'italic' }}>
                "{status.query}"
              </Typography>
            </CardContent>
          </Card>
        </Box>
      )}

      {/* Progress Updates */}
      {status && status.progress.length > 0 && (
        <Paper sx={{ mb: 3 }}>
          <Box sx={{ p: 2, display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
            <Typography variant="h6">Progress Updates</Typography>
            <IconButton onClick={() => setShowProgress(!showProgress)} size="small">
              {showProgress ? <CollapseIcon /> : <ExpandIcon />}
            </IconButton>
          </Box>
          <Collapse in={showProgress}>
            <List
              id="progress-list"
              sx={{
                maxHeight: 400,
                overflow: 'auto',
                bgcolor: 'background.default',
              }}
            >
              {status.progress.map((update: ProgressUpdate, index: number) => (
                <ListItem key={index} divider={index < status.progress.length - 1}>
                  <ListItemIcon>{TOOL_ICONS[update.tool] || <BrainIcon fontSize="small" />}</ListItemIcon>
                  <ListItemText
                    primary={update.message}
                    secondary={
                      <>
                        <Typography component="span" variant="caption" color="text.secondary">
                          {new Date(update.timestamp).toLocaleTimeString()} • {update.tool}
                        </Typography>
                        {update.details && Object.keys(update.details).length > 0 && (
                          <Typography component="div" variant="caption" sx={{ mt: 0.5 }}>
                            {JSON.stringify(update.details, null, 2)}
                          </Typography>
                        )}
                      </>
                    }
                  />
                </ListItem>
              ))}
            </List>
          </Collapse>
        </Paper>
      )}

      {/* Result Display */}
      {status && status.status === 'COMPLETED' && status.result && (
        <Paper sx={{ p: 3 }}>
          <Typography variant="h6" gutterBottom>
            Result
          </Typography>
          <Box
            sx={{
              '& table': {
                borderCollapse: 'collapse',
                width: '100%',
                mb: 2,
              },
              '& th, & td': {
                border: '1px solid',
                borderColor: 'divider',
                p: 1,
                textAlign: 'left',
              },
              '& th': {
                bgcolor: 'action.hover',
                fontWeight: 'bold',
              },
              '& code': {
                bgcolor: 'action.hover',
                p: 0.5,
                borderRadius: 1,
                fontFamily: 'monospace',
              },
              '& pre': {
                bgcolor: 'action.hover',
                p: 2,
                borderRadius: 1,
                overflow: 'auto',
              },
            }}
          >
            <ReactMarkdown>{status.result}</ReactMarkdown>
          </Box>
        </Paper>
      )}

      {/* Failed Execution */}
      {status && status.status === 'FAILED' && status.error && (
        <Alert severity="error">
          <Typography variant="subtitle2" gutterBottom>
            Execution Failed
          </Typography>
          <Typography variant="body2">{status.error}</Typography>
        </Alert>
      )}
    </Box>
  );
}
