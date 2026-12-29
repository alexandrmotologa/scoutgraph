import type { MetadataRoute } from "next";

const BASE_URL = "https://scoutgraph-henna.vercel.app";

export default function sitemap(): MetadataRoute.Sitemap {
  return [
    { url: `${BASE_URL}/`, changeFrequency: "weekly", priority: 1.0 },
    { url: `${BASE_URL}/citations`, changeFrequency: "weekly", priority: 0.8 },
    { url: `${BASE_URL}/sources`, changeFrequency: "weekly", priority: 0.7 },
  ];
}
