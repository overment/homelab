// Langfuse 4.97 native imports. No receiver, environment or trace input.
function tile(name, type, measure, aggregation, x) {
  const filters = [
    {column: 'type', type: 'stringOptions', operator: 'any of', value: [type]},
    {column: 'name', type: 'stringOptions', operator: 'any of', value: [`demo.${type.toLowerCase()}`]},
  ];
  const view = 'observations';
  const chartType = 'NUMBER';
  const description = `Synthetic ${type} observations only`;
  const query = {
    id: 'q0', label: name, view, filters, dimensions: [],
    metrics: [{id: `${aggregation}_${measure}`, measure, aggregation, label: name}],
  };
  const widget = {
    $langfuseWidget: true, version: 2, name, description, view,
    dimensions: [], metrics: [{measure, agg: aggregation}], filters,
    chartType, chartConfig: {type: chartType}, minVersion: 2,
    definition: {schemaVersion: 1, kind: 'multiQuery', config: {
      title: name, description, queries: [query], display: {chartType}, formulas: [],
    }},
  };
  return {type: 'widget', x, y: 0, x_size: 6, y_size: 3, widget};
}

function board(type, metric) {
  return {
    $langfuseDashboard: true, version: 1, name: `Demo: ${type}`, description: 'Synthetic example', filters: [],
    widgets: [tile('Calls', type, 'count', 'count', 0), tile(metric.label, type, metric.measure, metric.aggregation, 6)],
  };
}

export const templates = {
  generation: board('GENERATION', {label: 'Tokens', measure: 'totalTokens', aggregation: 'sum'}),
  tool: board('TOOL', {label: 'Median latency', measure: 'latency', aggregation: 'p50'}),
};

if (import.meta.main) {
  const name = process.argv[2];
  if (!Object.hasOwn(templates, name)) throw Error('Choose generation or tool');
  console.log(JSON.stringify(templates[name], null, 2));
}
