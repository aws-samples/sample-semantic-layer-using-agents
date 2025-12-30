// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useState } from 'react';
import {
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material';
import { Send as SendIcon, Download as DownloadIcon } from '@mui/icons-material';
import { useMutation } from '@tanstack/react-query';
import apiService from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorDisplay from '../common/ErrorDisplay';

interface QueryHistory {
  query: string;
  timestamp: Date;
  rowCount: number;
}

export default function NaturalLanguageQuery() {
  const [query, setQuery] = useState('');
  const [history, setHistory] = useState<QueryHistory[]>([]);

  const mutation = useMutation({
    mutationFn: () => apiService.executeNaturalLanguageQuery(query),
    onSuccess: (data) => {
      setHistory([
        {
          query,
          timestamp: new Date(),
          rowCount: data.row_count,
        },
        ...history.slice(0, 4), // Keep last 5 queries
      ]);
    },
  });

  const handleExecuteQuery = () => {
    if (query.trim()) {
      mutation.mutate();
    }
  };

  const handleKeyPress = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter' && event.ctrlKey) {
      handleExecuteQuery();
    }
  };

  const handleExportCSV = () => {
    if (!mutation.data) return;

    const { columns, rows } = mutation.data;
    const csv = [
      columns.join(','),
      ...rows.map(row => row.map(cell => `"${cell}"`).join(',')),
    ].join('\n');

    const blob = new Blob([csv], { type: 'text/csv' });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'query-results.csv';
    a.click();
    window.URL.revokeObjectURL(url);
  };

  const handleExportJSON = () => {
    if (!mutation.data) return;

    const { columns, rows } = mutation.data;
    const json = rows.map(row =>
      Object.fromEntries(columns.map((col, i) => [col, row[i]]))
    );

    const blob = new Blob([JSON.stringify(json, null, 2)], {
      type: 'application/json',
    });
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'query-results.json';
    a.click();
    window.URL.revokeObjectURL(url);
  };

  const exampleQueries = [
    'Show me all products with low stock',
    'Which customers are from Germany?',
    'What are the top 5 most expensive products?',
    'List all orders from the last 6 months',
    'Show me products that are discontinued',
  ];

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Natural Language Query
      </Typography>
      <Typography variant="body1" color="text.secondary" paragraph>
        Ask questions about your data in plain English. The system will convert your query to SQL and return results.
      </Typography>

      <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
        <TextField
          fullWidth
          multiline
          rows={4}
          label="Your Question"
          variant="outlined"
          placeholder="Enter your question in plain English..."
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          onKeyPress={handleKeyPress}
          helperText="Press Ctrl+Enter to execute"
        />

        <Box sx={{ mt: 2, display: 'flex', gap: 1 }}>
          <Button
            variant="contained"
            size="large"
            startIcon={<SendIcon />}
            onClick={handleExecuteQuery}
            disabled={!query.trim() || mutation.isPending}
            sx={{ flexGrow: 1 }}
          >
            {mutation.isPending ? 'Executing...' : 'Execute Query'}
          </Button>
        </Box>

        <Box sx={{ mt: 2 }}>
          <Typography variant="body2" color="text.secondary" gutterBottom>
            Try these example queries:
          </Typography>
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            {exampleQueries.map((example, index) => (
              <Chip
                key={index}
                label={example}
                onClick={() => setQuery(example)}
                variant="outlined"
                size="small"
              />
            ))}
          </Box>
        </Box>
      </Paper>

      {history.length > 0 && (
        <Paper elevation={1} sx={{ p: 2, mb: 3 }}>
          <Typography variant="h6" gutterBottom>
            Recent Queries
          </Typography>
          {history.map((item, index) => (
            <Card key={index} variant="outlined" sx={{ mb: 1, cursor: 'pointer' }} onClick={() => setQuery(item.query)}>
              <CardContent sx={{ py: 1, '&:last-child': { pb: 1 } }}>
                <Typography variant="body2" noWrap>
                  {item.query}
                </Typography>
                <Typography variant="caption" color="text.secondary">
                  {item.timestamp.toLocaleTimeString()} • {item.rowCount} rows
                </Typography>
              </CardContent>
            </Card>
          ))}
        </Paper>
      )}

      {mutation.isPending && <LoadingSpinner message="Executing query..." />}

      {mutation.isError && (
        <ErrorDisplay error={mutation.error as Error} onRetry={() => mutation.reset()} />
      )}

      {mutation.isSuccess && mutation.data && (
        <Box>
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 2 }}>
            <Typography variant="h6">
              Results ({mutation.data.row_count} rows)
              {mutation.data.execution_time && (
                <Typography component="span" variant="body2" color="text.secondary" sx={{ ml: 1 }}>
                  • {mutation.data.execution_time.toFixed(2)}s
                </Typography>
              )}
            </Typography>
            <Box sx={{ display: 'flex', gap: 1 }}>
              <Button
                size="small"
                startIcon={<DownloadIcon />}
                onClick={handleExportCSV}
              >
                Export CSV
              </Button>
              <Button
                size="small"
                startIcon={<DownloadIcon />}
                onClick={handleExportJSON}
              >
                Export JSON
              </Button>
            </Box>
          </Box>

          {mutation.data.row_count === 0 ? (
            <Paper elevation={1} sx={{ p: 3, textAlign: 'center' }}>
              <Typography color="text.secondary">
                Query executed successfully but returned no results.
              </Typography>
            </Paper>
          ) : (
            <TableContainer component={Paper} elevation={2} sx={{ maxHeight: 600 }}>
              <Table stickyHeader>
                <TableHead>
                  <TableRow>
                    {mutation.data.columns.map((column, index) => (
                      <TableCell key={index}>
                        <strong>{column}</strong>
                      </TableCell>
                    ))}
                  </TableRow>
                </TableHead>
                <TableBody>
                  {mutation.data.rows.map((row, rowIndex) => (
                    <TableRow key={rowIndex} hover>
                      {row.map((cell, cellIndex) => (
                        <TableCell key={cellIndex}>
                          {cell === null ? (
                            <em style={{ color: '#999' }}>null</em>
                          ) : (
                            String(cell)
                          )}
                        </TableCell>
                      ))}
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </TableContainer>
          )}
        </Box>
      )}
    </Box>
  );
}
