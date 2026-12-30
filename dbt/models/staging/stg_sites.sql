select plant_id as site_id, 'plant' as site_type, latitude, longitude
from {{ ref('plants') }}
union all
select supplier_id as site_id, 'supplier' as site_type, latitude, longitude
from {{ ref('suppliers') }}
