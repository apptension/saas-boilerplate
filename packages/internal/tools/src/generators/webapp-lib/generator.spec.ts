import { createTreeWithEmptyWorkspace } from '@nx/devkit/testing';
import { Tree, readProjectConfiguration } from '@nx/devkit';

import generator from './generator';
import { WebappLibGeneratorSchema } from './schema';

describe('tools generator', () => {
  let appTree: Tree;
  const options: WebappLibGeneratorSchema = { name: 'test' };

  beforeEach(() => {
    appTree = createTreeWithEmptyWorkspace();
  });

  it('should run successfully', async () => {
    await generator(appTree, options);
    const config = readProjectConfiguration(appTree, 'test');
    expect(config).toBeDefined();
  });

  describe('graphql/codegen.ts', () => {
    const readCodegen = (projectName: string) => {
      const { root } = readProjectConfiguration(appTree, projectName);
      return appTree.read(`${root}/graphql/codegen.ts`, 'utf-8');
    };

    it('points documents at the library folder, not the project name', async () => {
      await generator(appTree, { name: 'mylib', directory: 'webapp-libs' });

      const codegen = readCodegen('webapp-libs-mylib');
      expect(codegen).toContain("'../mylib/src/**/*.ts'");
      expect(codegen).toContain("'../mylib/src/**/*.tsx'");
      expect(codegen).not.toContain('webapp-libs-mylib');
    });

    it('uses the kebab-cased folder name', async () => {
      await generator(appTree, { name: 'MyLib', directory: 'webapp-libs' });

      const codegen = readCodegen('webapp-libs-my-lib');
      expect(codegen).toContain("'../my-lib/src/**/*.ts'");
      expect(codegen).toContain("'../my-lib/src/**/*.tsx'");
    });
  });
});
