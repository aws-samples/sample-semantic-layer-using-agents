// Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
// SPDX-License-Identifier: MIT-0

import { useState } from 'react';
import {
  Box,
  Button,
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
} from '@mui/material';
import { useMutation } from '@tanstack/react-query';
import apiService from '../../services/api';
import LoadingSpinner from '../common/LoadingSpinner';
import ErrorDisplay from '../common/ErrorDisplay';
import KnowledgeGraph from './KnowledgeGraph';

export default function GraphVisualization() {
  const [entity, setEntity] = useState('');
  const [depth, setDepth] = useState(2);
  const [relationshipType, setRelationshipType] = useState<string>('all');

  const mutation = useMutation({
    mutationFn: () =>
      apiService.queryGraph(
        entity,
        depth,
        relationshipType === 'all' ? undefined : relationshipType
      ),
  });

  const handleVisualize = () => {
    if (entity.trim()) {
      mutation.mutate();
    }
  };

  const handleKeyPress = (event: React.KeyboardEvent) => {
    if (event.key === 'Enter') {
      handleVisualize();
    }
  };

  const exampleEntities = [
    'Queso Cabrales',
    'Chai',
    'Maria Anders',
    'Tokyo Traders',
    'Exotic Liquids',
  ];

  const relationshipTypes = [
    { value: 'all', label: 'All Relationships' },
    { value: 'supplied_by', label: 'Supplied By' },
    { value: 'belongs_to', label: 'Belongs To' },
    { value: 'placed', label: 'Placed' },
    { value: 'contains', label: 'Contains' },
  ];

  return (
    <Box>
      <Typography variant="h4" gutterBottom>
        Knowledge Graph
      </Typography>
      <Typography variant="body1" color="text.secondary" paragraph>
        Visualize relationships between entities in the semantic layer. Explore how products, customers, suppliers, and documents are connected.
      </Typography>

      <Paper elevation={2} sx={{ p: 3, mb: 3 }}>
        <Grid container spacing={2}>
          <Grid item xs={12}>
            <TextField
              fullWidth
              label="Entity Name"
              variant="outlined"
              placeholder="Enter a product, customer, or supplier name..."
              value={entity}
              onChange={(e) => setEntity(e.target.value)}
              onKeyPress={handleKeyPress}
              helperText="Try: Queso Cabrales, Chai, Maria Anders, Tokyo Traders"
            />
          </Grid>

          <Grid item xs={12} sm={6}>
            <FormControl fullWidth>
              <InputLabel>Relationship Type</InputLabel>
              <Select
                value={relationshipType}
                label="Relationship Type"
                onChange={(e: SelectChangeEvent) => setRelationshipType(e.target.value)}
              >
                {relationshipTypes.map((type) => (
                  <MenuItem key={type.value} value={type.value}>
                    {type.label}
                  </MenuItem>
                ))}
              </Select>
            </FormControl>
          </Grid>

          <Grid item xs={12} sm={6}>
            <Typography gutterBottom>Depth: {depth} hops</Typography>
            <Slider
              value={depth}
              onChange={(_e, value) => setDepth(value as number)}
              min={1}
              max={5}
              step={1}
              marks
              valueLabelDisplay="auto"
            />
          </Grid>

          <Grid item xs={12}>
            <Button
              variant="contained"
              size="large"
              fullWidth
              onClick={handleVisualize}
              disabled={!entity.trim() || mutation.isPending}
            >
              {mutation.isPending ? 'Loading...' : 'Visualize Graph'}
            </Button>
          </Grid>
        </Grid>

        <Box sx={{ mt: 2 }}>
          <Typography variant="body2" color="text.secondary" gutterBottom>
            Try these example entities:
          </Typography>
          <Box sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            {exampleEntities.map((example, index) => (
              <Button
                key={index}
                variant="outlined"
                size="small"
                onClick={() => setEntity(example)}
              >
                {example}
              </Button>
            ))}
          </Box>
        </Box>
      </Paper>

      {mutation.isPending && <LoadingSpinner message="Building knowledge graph..." />}

      {mutation.isError && (
        <ErrorDisplay error={mutation.error as Error} onRetry={() => mutation.reset()} />
      )}

      {mutation.isSuccess && (
        <Box>
          {mutation.data.nodes.length === 0 ? (
            <Paper elevation={1} sx={{ p: 3, textAlign: 'center' }}>
              <Typography color="text.secondary">
                No relationships found for "{entity}". Try a different entity or increase the depth.
              </Typography>
            </Paper>
          ) : (
            <>
              <Typography variant="h6" gutterBottom>
                Graph: {mutation.data.nodes.length} nodes, {mutation.data.edges.length} edges
              </Typography>
              <Paper elevation={2} sx={{ p: 2 }}>
                <KnowledgeGraph data={mutation.data} />
              </Paper>
            </>
          )}
        </Box>
      )}
    </Box>
  );
}
