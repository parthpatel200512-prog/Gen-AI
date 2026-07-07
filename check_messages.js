const { Pool } = require('pg');

const pool = new Pool({
  connectionString: "postgresql://postgres:root@localhost:5432/nova_ai?schema=public",
});

async function run() {
  const client = await pool.connect();
  try {
    const res = await client.query('SELECT * FROM "Message" ORDER BY "createdAt" DESC LIMIT 10');
    console.log('--- Database Messages ---');
    console.log(JSON.stringify(res.rows, null, 2));
    console.log('-------------------------');
  } finally {
    client.release();
  }
}

run()
  .catch(console.error)
  .finally(() => pool.end());
