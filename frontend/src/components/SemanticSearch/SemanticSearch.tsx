// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useState } from 'react';
import {
  Box,
  Button,
  Card,
  CardContent,
  Chip,
  FormControl,
  Grid,
  InputLabel,
  MenuItem,
  Paper,
  Select,
  type SelectChangeEvent,
  Slider,
  TextField,
  Typography,
  InputAdornment,
} from '@mui/material';
import { Search as SearchIcon } from '@mui/icons-material';
import { useMutation } from '@tanstack/react-query';
import apiService from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorDisplay from '../common/ErrorDisplay';

export default function SemanticSearch() {
  const [query, setQuery] = useState('');
  const [indexName, setIndexName] = useState<'products' | 'documents'>('products');
  const [similarityThreshold, setSimilarityThreshold] = useState(0.5);
  const [limit, setLimit] = useState(10);

  const mutation = useMutation({
    mutationFn: () =>
      apiService.semanticSearch(query, indexName, limit, similarityThreshold),
  });

  const handleSearch = () => {
    if (query.trim()) {
      mutation.mutate();
    }
  };

  const handleIndexChange = (event: SelectChangeEvent<'products' | 'documents'>) => {
    setIndexName(event.target.value as 'products' | 'documents');
  };

  const handleKeyPress = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter') {
      handleSearch();
    }
  };

  const exampleQueries = [
    'dairy products from Europe',
    'cheese',
    'customer complaints',
    'quality issues',
    'supply chain documents',
  ];

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Semantic Search
      </Typography>
      <Typography variant="body1" color="text.secondary" paragraph>
        Search across products and documents using natural language. The system uses vector embeddings to find semantically similar items.
      </Typography>

      <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
        <Grid container spacing={2}>
          <Grid item xs={12}>
            <TextField
              fullWidth
              label="Search Query"
              variant="outlined"
              placeholder="Enter your search query..."
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyPress={handleKeyPress}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchIcon />
                  </InputAdornment>
                ),
              }}
            />
          </Grid>

          <Grid item xs={12} sm={6}>
            <FormControl fullWidth>
              <InputLabel>Search In</InputLabel>
              <Select value={indexName} label="Search In" onChange={handleIndexChange}>
                <MenuItem value="products">Products</MenuItem>
                <MenuItem value="documents">Documents</MenuItem>
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} sm={6}>
            <FormControl fullWidth>
              <InputLabel>Max Results</InputLabel>
              <Select
                value={limit}
                label="Max Results"
                onChange={(e) => setLimit(Number(e.target.value))}
              >
                <MenuItem value={5}>5</MenuItem>
                <MenuItem value={10}>10</MenuItem>
                <MenuItem value={20}>20</MenuItem>
                <MenuItem value={50}>50</MenuItem>
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12}>
            <Typography gutterBottom>
              Similarity Threshold: {similarityThreshold.toFixed(2)}
            </Typography>
            <Slider
              value={similarityThreshold}
              onChange={(_e, value) => setSimilarityThreshold(value as number)}
              min={0}
              max={1}
              step={0.05}
              marks
              valueLabelDisplay="auto"
            />
            <Typography variant="caption" color="text.secondary">
              Higher values return only very similar results
            </Typography>
          </Grid>

          <Grid item xs={12}>
            <Button
              variant="contained"
              size="large"
              fullWidth
              onClick={handleSearch}
              disabled={!query.trim() || mutation.isPending}
            >
              {mutation.isPending ? 'Searching...' : 'Search'}
            </Button>
          </Grid>
        </Grid>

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

      {mutation.isPending && <LoadingSpinner message="Searching..." />}

      {mutation.isError && (
        <ErrorDisplay error={mutation.error as Error} onRetry={() => mutation.reset()} />
      )}

      {mutation.isSuccess && (
        <Box>
          <Typography variant="h6" gutterBottom>
            Results ({mutation.data.length})
          </Typography>

          {mutation.data.length === 0 ? (
            <Paper elevation={1} sx={{ p: 3, textAlign: 'center' }}>
              <Typography color="text.secondary">
                No results found. Try adjusting your query or lowering the similarity threshold.
              </Typography>
            </Paper>
          ) : (
            <Grid container spacing={2}>
              {mutation.data.map((result, index) => (
                <Grid item xs={12} key={result.id || index}>
                  <Card elevation={2}>
                    <CardContent>
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 1 }}>
                        <Typography variant="h6">{result.title}</Typography>
                        <Chip
                          label={`Score: ${result.score.toFixed(3)}`}
                          color="primary"
                          size="small"
                        />
                      </Box>
                      <Chip
                        label={result.type}
                        size="small"
                        variant="outlined"
                        sx={{ mb: 2 }}
                      />
                      {result.description && (
                        <Typography variant="body2" color="text.secondary" paragraph>
                          {result.description}
                        </Typography>
                      )}
                      {result.content && (
                        <Typography
                          variant="body2"
                          color="text.secondary"
                          sx={{
                            overflow: 'hidden',
                            textOverflow: 'ellipsis',
                            display: '-webkit-box',
                            WebkitLineClamp: 3,
                            WebkitBoxOrient: 'vertical',
                          }}
                        >
                          {result.content}
                        </Typography>
                      )}
                      {result.metadata && Object.keys(result.metadata).length > 0 && (
                        <Box sx={{ mt: 2, display: 'flex', gap: 1, flexWrap: 'wrap' }}>
                          {Object.entries(result.metadata).map(([key, value]) => (
                            <Chip
                              key={key}
                              label={`${key}: ${value}`}
                              size="small"
                              variant="outlined"
                            />
                          ))}
                        </Box>
                      )}
                    </CardContent>
                  </Card>
                </Grid>
              ))}
            </Grid>
          )}
        </Box>
      )}
    </Box>
  );
}
