// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useState } from 'react';
import {
  Box,
  Card,
  CardContent,
  Grid,
  Pagination,
  TextField,
  Typography,
  InputAdornment,
  Chip,
} from '@mui/material';
import { Search as SearchIcon, LocationOn as LocationIcon } from '@mui/icons-material';
import { useQuery } from '@tanstack/react-query';
import apiService from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorDisplay from '../common/ErrorDisplay';

export default function CustomerBrowser() {
  const [searchTerm, setSearchTerm] = useState('');
  const [page, setPage] = useState(1);
  const itemsPerPage = 12;

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['customers'],
    queryFn: () => apiService.getCustomers(100, 0),
    staleTime: 5 * 60 * 1000,
  });

  if (isLoading) {
    return <LoadingSpinner message="Loading customers..." />;
  }

  if (error) {
    return <ErrorDisplay error={error as Error} onRetry={() => refetch()} />;
  }

  const customers = data || [];

  // Filter customers based on search term
  const filteredCustomers = customers.filter(
    (customer) =>
      customer.company_name.toLowerCase().includes(searchTerm.toLowerCase()) ||
      customer.contact_name?.toLowerCase().includes(searchTerm.toLowerCase()) ||
      customer.city?.toLowerCase().includes(searchTerm.toLowerCase()) ||
      customer.country?.toLowerCase().includes(searchTerm.toLowerCase())
  );

  // Pagination
  const totalPages = Math.ceil(filteredCustomers.length / itemsPerPage);
  const startIndex = (page - 1) * itemsPerPage;
  const paginatedCustomers = filteredCustomers.slice(
    startIndex,
    startIndex + itemsPerPage
  );

  const handlePageChange = (_event: React.ChangeEvent<unknown>, value: number) => {
    setPage(value);
  };

  return (
    <Box>
      <Box sx={{ mb: 3 }}>
        <TextField
          fullWidth
          variant="outlined"
          placeholder="Search customers by name, city, or country..."
          value={searchTerm}
          onChange={(e) => {
            setSearchTerm(e.target.value);
            setPage(1);
          }}
          InputProps={{
            startAdornment: (
              <InputAdornment position="start">
                <SearchIcon />
              </InputAdornment>
            ),
          }}
        />
      </Box>

      <Typography variant="body2" color="text.secondary" gutterBottom>
        Showing {paginatedCustomers.length} of {filteredCustomers.length} customers
      </Typography>

      <Grid container spacing={2} sx={{ mt: 1 }}>
        {paginatedCustomers.map((customer) => (
          <Grid item xs={12} sm={6} md={4} key={customer.customer_id}>
            <Card elevation={2} sx={{ height: '100%' }}>
              <CardContent>
                <Typography variant="h6" gutterBottom>
                  {customer.company_name}
                </Typography>
                {customer.contact_name && (
                  <Typography variant="body2" color="text.secondary" gutterBottom>
                    <strong>Contact:</strong> {customer.contact_name}
                  </Typography>
                )}
                {customer.contact_title && (
                  <Typography variant="body2" color="text.secondary" gutterBottom>
                    <strong>Title:</strong> {customer.contact_title}
                  </Typography>
                )}
                <Box sx={{ mt: 2, display: 'flex', alignItems: 'center', gap: 0.5 }}>
                  <LocationIcon fontSize="small" color="action" />
                  <Typography variant="body2" color="text.secondary">
                    {[customer.city, customer.country].filter(Boolean).join(', ')}
                  </Typography>
                </Box>
                {customer.phone && (
                  <Typography variant="body2" color="text.secondary" sx={{ mt: 1 }}>
                    {customer.phone}
                  </Typography>
                )}
                <Box sx={{ mt: 2 }}>
                  <Chip label={customer.customer_id} size="small" variant="outlined" />
                </Box>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>

      {totalPages > 1 && (
        <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
          <Pagination
            count={totalPages}
            page={page}
            onChange={handlePageChange}
            color="primary"
          />
        </Box>
      )}
    </Box>
  );
}
