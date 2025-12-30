// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import {
  Box,
  Card,
  CardContent,
  Grid,
  Typography,
  Chip,
} from '@mui/material';
import { TableChart as TableIcon } from '@mui/icons-material';
import { useQuery } from '@tanstack/react-query';
import apiService from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorDisplay from '../common/ErrorDisplay';

export default function TableBrowser() {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['tables'],
    queryFn: () => apiService.getTables(),
    staleTime: 5 * 60 * 1000,
  });

  if (isLoading) {
    return <LoadingSpinner message="Loading tables..." />;
  }

  if (error) {
    return <ErrorDisplay error={error as Error} onRetry={() => refetch()} />;
  }

  const tables = data || [];

  return (
    <Box>
      <Typography variant="body2" color="text.secondary" gutterBottom>
        {tables.length} tables in the database
      </Typography>

      <Grid container spacing={2} sx={{ mt: 1 }}>
        {tables.map((table) => (
          <Grid item xs={12} sm={6} md={4} key={table.table_name}>
            <Card elevation={2}>
              <CardContent>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 2 }}>
                  <TableIcon color="primary" />
                  <Typography variant="h6">
                    {table.table_name}
                  </Typography>
                </Box>
                <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                  <Chip
                    label={`${table.row_count} rows`}
                    size="small"
                    color="primary"
                    variant="outlined"
                  />
                  {table.column_count && (
                    <Chip
                      label={`${table.column_count} columns`}
                      size="small"
                      variant="outlined"
                    />
                  )}
                </Box>
                {table.columns && table.columns.length > 0 && (
                  <Box sx={{ mt: 2 }}>
                    <Typography variant="body2" color="text.secondary" gutterBottom>
                      <strong>Columns:</strong>
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      {table.columns.slice(0, 5).join(', ')}
                      {table.columns.length > 5 && '...'}
                    </Typography>
                  </Box>
                )}
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>
    </Box>
  );
}
