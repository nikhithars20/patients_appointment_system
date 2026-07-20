FROM node:20-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm install --legacy-peer-deps && npm install react-is

COPY . .

EXPOSE 3000

ENV NODE_ENV=production
CMD ["npm", "run", "dev", "--", "--port", "3000", "--host", "0.0.0.0"]
