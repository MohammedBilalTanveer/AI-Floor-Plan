/// <reference types="vitest" />
import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  return {
    plugins: [react()],
    // one copy of three and react-three-fiber however a module reaches them, and the photo renderer (loaded only when
    // a photo is taken) bundled at start-up: discovered later, Vite re-bundles the 3D libraries while a page is open,
    // and that page then mixes two copies of react-three-fiber ("Hooks can only be used within the Canvas")
    resolve: { dedupe: ["react", "react-dom", "three", "@react-three/fiber"] },
    optimizeDeps: {
      include: [
        "three-gpu-pathtracer", "three-mesh-bvh", "three/examples/jsm/exporters/GLTFExporter.js", "three/examples/jsm/geometries/RoundedBoxGeometry.js",
        "three/examples/jsm/libs/meshopt_decoder.module.js", "three/examples/jsm/loaders/GLTFLoader.js", "three/examples/jsm/loaders/RGBELoader.js",
      ],
    },
    server: {
      port: 5173,
      proxy: {
        // dev only: forwards /api to the FastAPI backend (configure with VITE_PROXY_TARGET)
        "/api": { target: env.VITE_PROXY_TARGET || "http://localhost:8000", changeOrigin: true },
      },
    },
    test: {
      environment: "jsdom",
      setupFiles: ["./src/tests/setup.ts"],
      include: ["src/**/*.test.{ts,tsx}"],
      css: false,
    },
  };
});
