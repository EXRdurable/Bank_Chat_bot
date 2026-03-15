import React from 'react';
import ReactDOM from 'react-dom/client';
import './index.css';
import App from './App';

const root = ReactDOM.createRoot(document.getElementById('root'));
// StrictMode helps surface unsafe patterns while developing the React app.
root.render(<React.StrictMode><App /></React.StrictMode>);
